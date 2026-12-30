"""CK2b-P2-5, the hook in the nightly reader: under which stored product a listing goes.

Two switches, absent by default: ENABLE_KB_KEY_SPLIT and ENABLE_KB_KEY_JOIN ("true"
counts, "apply" files). Off is the reader of today: nothing is imported, read or logged.
The rule itself (app/services/kb_key_join.py) has its own test file; here stands only
what the reader does with it, beside the kept cut (RDR-KEEP) too.

Hermetic: the D09 rig (fake fetch, clock and in-memory client), over a store that keeps
the products and prices from night to night. Every host, house and perfume is invented.
"""

import importlib
import importlib.util
import itertools
import json
import logging
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_rdr_keep_cut as cut
from tests import test_rdr_retry as rty
from tests import test_s81_d09_feed_walker as d09

ROOT = Path(__file__).resolve().parents[1]
SPLIT, JOIN = "ENABLE_KB_KEY_SPLIT", "ENABLE_KB_KEY_JOIN"
COPY = "ENABLE_FEED_WALKER_COPY_MARK"
OWN_BRANDS = "FEED_WALKER_OWN_BRAND_HOSTS"
MODULE = "app.services.kb_key_join"
TABLES = ("kb_products", "kb_variants", "kb_offers")
ONE, TWO = "shop-one.example.test", "shop-two.example.test"  # TWO stands in the list
FAR = "shop-far.example.test"  # a shop outside the list that sells the stored products
SHOP = rty._h("S1")  # the shop of the kept cut's own bench
BUSY = rty._no(None)  # a 429 that names no time
TH = "Testhouse"
WOMEN = "Ember Nine for Women EDP"
MEN = "Ember Nine for Men EDP 100ml"
EMBER = "fragrances|testhouse|ember-nine|EDP"
OWN_MEN = "fragrances|testhouse|ember-nine~testhouse~men~bottle|EDP"
CEDAR_MEN = "Cedar Hill for Men EDP 100ml"
CEDAR = "fragrances|testhouse|cedar-hill|EDP"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    hra._clean_env(monkeypatch)
    monkeypatch.setenv("FEED_WALKER_CURRENCY_PROBES", "0")
    _common, fw = d09._mods()
    if hasattr(fw, "TITLE_HOUSES_FILE"):
        listed = tmp_path / "title_houses.json"
        listed.write_text(json.dumps({"hosts": [TWO]}), encoding="utf-8")
        monkeypatch.setattr(fw, "TITLE_HOUSES_FILE", str(listed))
    yield


@pytest.fixture
def small_pages(monkeypatch):
    """A full page of a shop's list has two listings."""
    monkeypatch.setattr(d09._mods()[1], "SHOPIFY_PAGE", 2)


# ------------------------------------------------------------------------- the store
def _stored(pid, brand, name, *hosts):
    offers = [{"merchant_id": host} for host in (hosts or (FAR,))]
    variants = [{"kb_offers": offers}]
    return {"id": pid, "brand": brand, "name": name, "kb_variants": variants}


STORE = [
    _stored(EMBER, TH, WOMEN),
    _stored("fragrances|velmora|amber-heath|EDP", "Velmora", "Amber Heath EDP"),
]


def _key(row):
    """What makes one stored price: the table's unique key."""
    from app.services import kb_service as kb

    columns = kb.KB_OFFER_OBSERVATION_KEY
    return tuple(float(row[c]) if c == "amount" else row[c] for c in columns)


class Shelf(cut.Store):
    """What the store holds from night to night: each product under the name that came
    first, and the prices. It answers the kept cut's two questions (cut.Store) and takes
    what the reader writes the way the tables do."""

    def __init__(self, products=STORE):
        super().__init__()
        self.products = {row["id"]: row for row in products}

    def take(self, query):
        """The rows that a write put in or changed: what is there already stays."""
        ((args, _named),) = query.arg(query.kind())
        if query.kind() == "update":
            asked = _key(dict(pair for pair, _named in query.arg("eq")))
            found = [row for row in self.rows if _key(row) == asked]
            for row in found:
                row.update(args[0])
            return found
        new = []
        for row in args[0]:
            if query.table == "kb_products" and row["id"] not in self.products:
                made = _stored(row["id"], row["brand"], row["name"], SHOP)
                self.products[row["id"]] = made
                new.append(row)
            if query.table == "kb_offers" and _key(row) not in map(_key, self.rows):
                number = "%04d" % (9999 - len(self.rows))
                new.append({**row, "id": number, "amount": float(row["amount"])})
                self.rows.append(new[-1])
        return new

    def nights_later(self, nights=1):
        """The clock of the bench stands still, so the prices grow older instead."""
        for row in self.rows:
            seen = datetime.fromisoformat(row["last_seen"]) - timedelta(days=nights)
            row["last_seen"] = seen.isoformat()


class _Answer:
    def __init__(self, data, count=None):
        self.data, self.count = data, count


class StoreQuery(d09.FakeQuery):
    """The D09 query over a shelf, and the two reads of the stored products."""

    def execute(self):
        client, kind = self.client, self.kind()
        if self.table != "kb_products" or kind != "select":
            answer = super().execute()
            if kind == "select" or self.table not in ("kb_products", "kb_offers"):
                return answer
            return _Answer(client.shelf.take(self))
        client.events.append(("db", self.table, kind))
        client.executed.append(self)
        client.reads += 1
        if client.reads <= client.broken:
            raise RuntimeError("fake-read-failure")
        stored = sorted(client.shelf.products.values(), key=lambda row: row["id"])
        if not self.arg("range"):
            return _Answer(stored[:1], len(stored) + client.missing)
        (((start, end), _named),) = self.arg("range")
        assert self.arg("order"), "a paged read without an order"
        return _Answer(stored[start : end + 1])


class StoreClient(d09.FakeClient):
    def __init__(self, events, merchants, shelf, broken=0, missing=0, fail=None):
        super().__init__(events, merchants, fail=fail)
        self.shelf, self.broken, self.missing = shelf, broken, missing
        self.reads = 0

    def table(self, name):
        made = StoreQuery(self, name)
        return cut.Table(self.shelf, made) if name == "kb_offers" else made


# --------------------------------------------------------------- the shops and the run
def _listing(i, title, vendor=TH, price="45.000", **more):
    made = d09._shop_product(i, title=title, vendor=vendor)
    made.update(product_type="Perfume", tags=["fragrance"], handle="page-%d" % i)
    made.update(more)
    made["variants"][0]["price"] = price
    return made


def _pages(*pages, end=None):
    """A shop's list, page by page; ``end``: what it answers behind them, else an empty
    page."""

    def answer(url):
        number = int(url.rsplit("page=", 1)[1])
        if number <= len(pages):
            return d09._shop_page(pages[number - 1])
        return d09._shop_page([]) if end is None else end

    return answer


def _run(
    monkeypatch,
    tmp_path,
    caplog,
    shops,
    *,
    split=None,
    join=None,
    keep=None,
    copy=None,
    own=None,
    mode="apply",
    stored=STORE,
    shelf=None,
    kinds=None,
    clock=None,
    **store,
):
    """One run of the reader. shops: host -> its listings, or an answer of the shop;
    kinds: host -> the kind of a shop that is not Shopify; copy, own: the copy mark's
    switch and its list of own brands. The rule takes a house only while that mark is not
    off."""
    common, fw = d09._mods()
    words = {SPLIT: split, JOIN: join, cut.KEEP: keep, COPY: copy, OWN_BRANDS: own}
    for name, word in words.items():
        d09._set(monkeypatch, name, word)
    merchants, routes = [], {}
    for rank, (host, feed) in enumerate(shops.items(), 1):
        kind = (kinds or {}).get(host, "shopify")
        merchants.append(d09._merchant(host, mechanism=kind, rank=rank))
        if isinstance(feed, list):
            feed = (d09._woo_page if kind == rty.WOO else d09._shop_page)(feed)
        path = "/wp-json" if kind == rty.WOO else "/products.json"
        routes["https://" + host + path] = feed
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes, clock=clock)
    rig.shelf = Shelf(stored) if shelf is None else shelf
    rig.client = StoreClient(rig.events, merchants, rig.shelf, **store)
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    report = tmp_path / "report.json"
    assert d09._run(fw, mode, monkeypatch, ["--report", str(report)]) == 0
    records = [r for r in caplog.records[start:] if r.name in d09.G2_LOGGERS]
    rig.lines = [record.getMessage() for record in records]
    rig.report = d09._report(report)
    return rig


def _ids(rig, table="kb_products"):
    columns = {
        "kb_products": "id",
        "kb_variants": "product_id",
        "kb_offers": "variant_id",
    }
    return [row[columns[table]] for row in rig.client.rows(table)]


def _line(rig, words):
    found = [line for line in rig.lines if " %s " % words in line + " "]
    assert len(found) == 1, "%d lines %s" % (len(found), words)
    return found[0]


def _numbers(line):
    return {k: int(v) for k, v in re.findall(r"(\w+)=(-?\d+)", line)}


def _total(rig, *words):
    """These counts of the run's last line of the rule."""
    total = _numbers(_line(rig, "key_total"))
    return [total[word] for word in words]


def _moves(rig, host=""):
    """The lines of the moves, of one shop or of all."""
    return [line for line in rig.lines if " key_move host=" + host in line]


def _tables(rig):
    return {table: rig.client.rows(table) for table in TABLES}


def _all_of(rig):
    asked = [(f["url"], f["headers"]) for f in rig.fetches]
    return hra._digest(rig.report), _tables(rig), rig.events, rig.lines, asked


def _held(rig):
    """The kept cut's line on the bench's one shop, without the reader's prefix."""
    line = _line(rig, "keep_cut host=" + SHOP)
    return line[line.index("keep_cut") :]


def _shown(monkeypatch, shelf):
    """The products whose price of this shop the stored price step shows an hour on."""
    sizes = cut._step_shows(monkeypatch, shelf.rows)
    return {size.rsplit("|", 1)[0] for size in sizes}


SHOPS = {ONE: [_listing(0, MEN), _listing(1, "Cedar Hill EDP 100ml")]}


AMBER = "fragrances|velmora|amber-heath|EDP"
AMBER_TITLE = "Amber Heath EDP 100ml by Velmora"
WOMEN_STORED, AMBER_STORED = STORE
# the key of MEN under another id, and a perfume that is stored for women alone
SPELT = "fragrances|testhouse|ember-nine-perfume-spray|EDP"
SPELT_STORED = _stored(SPELT, TH, "Ember Nine EDP for Men Natural Spray")
CEDAR_STORED = _stored(CEDAR, TH, "Cedar Hill for Women EDP")
MOVE_FIELDS = "word brand title address from_id from_name to_id to_name".split()
# listings that each make one move: apart, by an equal key, to the house of the title
APART = "Cedar Hill for Men EDP %d0ml"
BY_KEY = "Ember Nine for Men EDP %d0ml"
TO_HOUSE = "Amber Heath EDP %d0ml by Velmora"


def _sizes(title, count):
    """So many listings of one perfume, each in a size of its own."""
    return [_listing(n, title % (n + 3)) for n in range(count)]


def _said(rig, host=""):
    """What the lines of the moves hold, the fields in the order of the line."""
    return [json.loads(line[line.index("{") :]) for line in _moves(rig, host)]


# ------------------------------------------------------------- off, counting, filing
@pytest.mark.usefixtures("small_pages")
@pytest.mark.parametrize("keep", [None, "apply"])
def test_ck2b_p2_5_h01_off_is_the_reader_of_today(monkeypatch, tmp_path, caplog, keep):
    """CONTROL: absent and every word for off, "dry" too: the same run, beside a kept
    cut too, and nothing of the unit is touched."""
    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    page = [_listing(0, MEN), _listing(1, CEDAR_MEN)]
    shops = {ONE: _pages(page), SHOP: _pages(page, end=BUSY)}
    absent = _run(monkeypatch, tmp_path, caplog, shops, keep=keep)
    assert _ids(absent) == [EMBER, CEDAR] * (2 if keep else 1)
    assert absent.client.reads == 0
    assert not [line for line in absent.lines if "key_" in line]
    for word in [w for w in d09.OFF_SPELLINGS if w is not None] + ["dry"]:
        words = {"split": word, "join": word, "keep": keep}
        rig = _run(monkeypatch, tmp_path, caplog, shops, **words)
        assert _all_of(rig) == _all_of(absent), word
        assert rig.sleeps == absent.sleeps, word
    assert MODULE not in sys.modules


def test_ck2b_p2_5_h02_true_counts_and_files_as_today(monkeypatch, tmp_path, caplog):
    today = _run(monkeypatch, tmp_path, caplog, SHOPS)
    rig = _run(monkeypatch, tmp_path, caplog, SHOPS, split="true", join="true")
    assert _tables(rig) == _tables(today) and rig.report == today.report
    assert [line for line in rig.lines if " key_" not in line] == today.lines
    assert [f["url"] for f in rig.fetches] == [f["url"] for f in today.fetches]
    start = _line(rig, "key_rule")
    assert "split=dry join=dry" in start
    assert (_numbers(start)["products"], _numbers(start)["index_failed"]) == (2, 0)
    words = ("shops", "listings", "own_gender", "new_silent")
    assert _total(rig, *words) == [1, 2, 1, 1]
    assert (today.client.reads, rig.client.reads) == (0, 2)


def test_ck2b_p2_5_h03_apply_files_a_listing_apart_in_every_table(
    monkeypatch, tmp_path, caplog
):
    rig = _run(monkeypatch, tmp_path, caplog, SHOPS, split="apply")
    assert _ids(rig) == _ids(rig, "kb_variants") == [OWN_MEN, CEDAR]
    assert _ids(rig, "kb_offers") == [OWN_MEN + "|100", CEDAR + "|100"]
    row = rig.client.rows("kb_products")[0]
    assert (row["brand"], row["name"], row["concentration"]) == (TH, MEN, "EDP")


def test_ck2b_p2_5_h04_apply_joins_by_an_equal_key(monkeypatch, tmp_path, caplog):
    """Joining never goes further than setting apart."""
    spelt = "fragrances|testhouse|ember-nine-perfume-spray|EDP"  # the same key
    stored = [_stored(spelt, TH, "Ember Nine EDP for Men Natural Spray")]
    shops = {ONE: [_listing(0, MEN)]}
    for split, join, filed in (
        ("apply", "apply", spelt),
        ("apply", "true", EMBER),
        ("true", "apply", EMBER),
        (None, "apply", EMBER),
    ):
        words = {"split": split, "join": join, "stored": stored}
        rig = _run(monkeypatch, tmp_path, caplog, shops, **words)
        assert _ids(rig) == [filed], (split, join)


def test_ck2b_p2_5_h05_the_house_comes_before_the_id(monkeypatch, tmp_path, caplog):
    """Only at a shop of the list. The id, the brand of the row and the product found
    all follow the house."""
    feed = [_listing(0, "Amber Heath EDP 100ml by Velmora")]
    shops = {ONE: feed, TWO: feed}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="apply", copy="true")
    first, second = rig.client.rows("kb_products")
    assert first["id"].startswith("fragrances|testhouse|") and first["brand"] == TH
    assert second["id"] == "fragrances|velmora|amber-heath|EDP"
    assert second["brand"] == "Velmora" and _total(rig, "own_house") == [1]
    counted = _run(monkeypatch, tmp_path, caplog, shops, split="true", copy="true")
    assert [row["brand"] for row in counted.client.rows("kb_products")] == [TH, TH]
    assert _total(counted, "own_house") == [1]


def test_ck2b_p2_5_h06_a_failed_read_is_tried_once_more_then_the_run_is_as_off(
    monkeypatch, tmp_path, caplog
):
    again = _run(monkeypatch, tmp_path, caplog, SHOPS, split="apply", broken=1)
    assert _ids(again)[0] == OWN_MEN
    assert _numbers(_line(again, "key_rule"))["index_failed"] == 0
    today = _run(monkeypatch, tmp_path, caplog, SHOPS)
    for case in (
        {"broken": 9},
        {"missing": 1},
        {"missing": -len(STORE)},  # the table's own number is 0, and products came
        {"stored": []},
        {"stored": [_stored(EMBER, TH, WOMEN, TWO)]},  # no shop outside the list
    ):
        words = {"split": "apply", "join": "apply", **case}
        rig = _run(monkeypatch, tmp_path, caplog, SHOPS, **words)
        assert _tables(rig) == _tables(today) and rig.report == today.report, case
        assert _numbers(_line(rig, "key_rule"))["index_failed"] == 1, case
        assert [line for line in rig.lines if " key_" not in line] == today.lines, case
        others = ("key_total", "key_move", "key_shop")
        assert not [x for x in rig.lines if any(word in x for word in others)], case


@pytest.mark.parametrize(
    "text",
    [
        None,
        "{",
        "[]",
        "{}",
        '{"hosts": []}',
        '{"hosts": ["Shop.Example.test"]}',
        '{"hosts": [1]}',
        '{"hosts": "shop-two.example.test"}',
    ],
)
def test_ck2b_p2_5_h07_a_list_that_cannot_be_read_is_a_failed_read(
    monkeypatch, tmp_path, caplog, text
):
    _common, fw = d09._mods()
    d09._attr(fw, "TITLE_HOUSES_FILE")
    path = tmp_path / "broken.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(fw, "TITLE_HOUSES_FILE", str(path))
    rig = _run(monkeypatch, tmp_path, caplog, SHOPS, split="apply")
    assert _ids(rig)[0] == EMBER
    assert _numbers(_line(rig, "key_rule"))["index_failed"] == 1


def test_ck2b_p2_5_h08_a_write_that_broke_off(monkeypatch, tmp_path, caplog):
    """Nobody knows what of it is stored. So the second shop's listing is compared with
    the first shop's product, as after a good write, and that shop is not counted."""
    feed = [_listing(0, CEDAR_MEN)]
    shops, words = {ONE: feed, TWO: feed}, {"split": "apply", "join": "apply"}
    counts = ("shops", "listings", "new", "stays")
    good = _run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _total(good, *counts) == [2, 2, 1, 1]
    failed = []

    def first_write(query):
        return query.kind() == "upsert" and not failed and not failed.append(1)

    words["fail"] = first_write
    broken = _run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _total(broken, *counts) == [1, 1, 0, 1]
    for rig, first in ((good, "True"), (broken, "None")):
        assert " stored=%s " % first in _line(rig, "key_shop host=" + ONE)
        assert " stored=True known=3 " in _line(rig, "key_shop host=" + TWO)


def test_ck2b_p2_5_h36_a_write_that_broke_off_has_no_line_of_a_move(
    monkeypatch, tmp_path, caplog
):
    """CONTROL, STATED LIMIT: some of the shop's rows may stand, and the rule hands no
    move out. The shop's line says it."""
    writes = []

    def third(query):
        return query.kind() == "upsert" and not writes.append(1) and len(writes) == 3

    words = {"split": "apply", "join": "apply", "fail": third}
    rig = _run(monkeypatch, tmp_path, caplog, {ONE: [_listing(0, MEN)]}, **words)
    assert OWN_MEN in rig.shelf.products and rig.shelf.rows == []
    line = _line(rig, "key_shop host=" + ONE)
    assert " stored=None " in line and line.endswith(" logged 0 of 0")
    assert _numbers(line)["listings"] == 0 and _moves(rig) == []
    assert _line(rig, "key_total").endswith(" logged 0 of 0")


def test_ck2b_p2_5_h09_what_the_reader_refuses_never_reaches_the_rule(
    monkeypatch, tmp_path, caplog
):
    feed = [
        _listing(0, "Leather Wallet", product_type="Accessories", tags=[]),
        _listing(1, "Ember Nine Replica for Men EDP 100ml"),
        _listing(2, MEN, vendor=""),
        _listing(3, "Testhouse EDP 100ml"),  # no name but its house
        _listing(4, "Ember Nine for Men EDP " + "x" * 240),  # too long for the table
        _listing(5, MEN),
    ]
    today = _run(monkeypatch, tmp_path, caplog, {ONE: feed})
    words = {"split": "apply", "join": "apply"}
    rig = _run(monkeypatch, tmp_path, caplog, {ONE: feed}, **words)
    assert rig.report["hosts"] == today.report["hosts"]
    assert (_ids(today), _ids(rig)) == ([EMBER], [OWN_MEN])
    assert _total(rig, "listings") == [1]


@pytest.mark.parametrize("kind", ["shopify", rty.WOO])
def test_ck2b_p2_5_h10_the_page_address_goes_with_the_listing(
    monkeypatch, tmp_path, caplog, kind
):
    """An address that states the stored product's side keeps the listing there."""
    for page, filed in (("ember-nine-for-women-edp", EMBER), ("page-a", OWN_MEN)):
        made = _listing(0, MEN, handle=page)
        if kind == rty.WOO:
            link = "https://%s/product/%s/" % (ONE, page)
            made = d09._woo_product(name=MEN, brands=[{"name": TH}], permalink=link)
        words = {"split": "apply", "kinds": {ONE: kind}}
        rig = _run(monkeypatch, tmp_path, caplog, {ONE: [made]}, **words)
        assert _ids(rig) == [filed], page
        assert _total(rig, "address_stays") == [int(filed == EMBER)], page


def test_ck2b_p2_5_h11_a_move_is_one_line_with_the_shop(monkeypatch, tmp_path, caplog):
    feed = [_listing(0, MEN), _listing(1, "Ember Nine\nfor Him EDP 100ml")]
    rig = _run(monkeypatch, tmp_path, caplog, {ONE: feed}, split="true")
    moves = _moves(rig)
    head = " key_move host=%s {" % ONE
    assert len(moves) == 2 and all(head in line for line in moves)
    assert not [line for line in moves if "\n" in line]
    move = json.loads(moves[0][moves[0].index("{") :])
    names = "word brand title address from_id from_name to_id to_name".split()
    assert sorted(move) == sorted(names)
    found = (move["word"], move["brand"], move["from_id"], move["to_id"])
    assert found == ("own_gender", TH, EMBER, OWN_MEN)


def test_ck2b_p2_5_h22_a_shops_line_says_what_was_judged_and_what_is_logged(
    monkeypatch, tmp_path, caplog
):
    """The rule judges every listing that the reader keeps, and no other. The shop's
    line stands behind the reader's own line of the shop and in front of the moves. The
    numbers of the whole night stand in the run's last line alone."""
    wallet = _listing(2, "Leather Wallet", product_type="Accessories", tags=[])
    first = [_listing(0, MEN), _listing(1, "Cedar Hill EDP 100ml"), wallet]
    second = [_listing(0, MEN), _listing(1, "Amber Heath EDP 100ml by Velmora")]
    shops = {ONE: first, TWO: second, FAR: BUSY}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="true", copy="true")
    lines = {host: _line(rig, "key_shop host=" + host) for host in shops}
    kept = {host["host"]: host["kept"] for host in rig.report["hosts"]}
    assert kept == {ONE: 2, TWO: 2, FAR: 0}
    for host, line in lines.items():
        numbers = _numbers(line)
        assert numbers["kept"] == numbers["listings"] == kept[host]
        assert not {"products", "shops", "own_products"} & set(numbers)
        assert " stored=%s " % (host != FAR) in line
    # the products at the beginning of each walk: the store's, and what came in since
    assert [_numbers(line)["known"] for line in lines.values()] == [2, 3, 4]
    # of the shop alone, not of the night until then
    found = [
        [_numbers(line)[word] for word in ("own_gender", "own_house", "new")]
        for line in lines.values()
    ]
    assert found == [[1, 0, 1], [1, 1, 1], [0, 0, 0]]
    ends = [line.split(" logged ")[1] for line in lines.values()]
    assert ends == ["1 of 1", "2 of 2", "0 of 0"]
    of_one = [i for i, line in enumerate(rig.lines) if "host=%s " % ONE in line + " "]
    assert " reason=" in rig.lines[of_one[0]]
    at = rig.lines.index(lines[ONE])
    assert of_one[-2:] == [at, at + 1] and rig.lines[at + 1] == _moves(rig, ONE)[0]
    assert _line(rig, "key_total").endswith(" logged 3 of 3")


@pytest.mark.parametrize("room, first, second", [(3, 2, 1), (2, 2, 0), (1, 1, 0)])
def test_ck2b_p2_5_h23_a_cut_of_the_log_is_never_silent(
    monkeypatch, tmp_path, caplog, room, first, second
):
    """Two rooms for the night. This one is for every move but those whose old id stands
    in their line alone: they have their own (h31, h32). What is cut stands in the
    shop's line and in the last."""
    _common, fw = d09._mods()
    assert d09._attr(fw, "KEY_MOVE_LINES") >= 1000
    monkeypatch.setattr(fw, "KEY_MOVE_LINES", room)
    feed = [_listing(0, MEN), _listing(1, "Ember Nine for Him EDP 100ml")]
    shops = {ONE: feed, TWO: feed}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="true")
    for host, number in ((ONE, first), (TWO, second)):
        line = _line(rig, "key_shop host=" + host)
        assert line.endswith(" logged %d of 2" % number)
        assert len(_moves(rig, host)) == number
        assert _numbers(line)["own_gender"] == 2
    assert _line(rig, "key_total").endswith(" logged %d of 4" % (first + second))


def test_ck2b_p2_5_h24_the_moves_go_out_in_blocks(monkeypatch, tmp_path, caplog):
    """The job's host drops what is above 500 lines a second. Other lines of the shop stand
    in front of the first block, so it waits too; a shop without a move does not."""
    _common, fw = d09._mods()
    assert 0 < d09._attr(fw, "KEY_MOVE_BLOCK") <= 250
    monkeypatch.setattr(fw, "KEY_MOVE_BLOCK", 2)
    waits = []

    async def sleep(seconds):
        lines = [record.getMessage() for record in caplog.records]
        if seconds:  # the bench's own fetch gives way with a wait of nothing
            waits.append((seconds, len([x for x in lines if " key_move " in x])))

    monkeypatch.setattr(fw.asyncio, "sleep", sleep)
    feed = [_listing(n, "Ember Nine for Men EDP %d0ml" % (n + 3)) for n in range(5)]
    rig = _run(monkeypatch, tmp_path, caplog, {ONE: feed}, split="true")
    assert len(_moves(rig)) == 5 and waits == [(1, 0), (1, 2), (1, 4)]
    waits.clear()
    feed = [_listing(9, "Cedar Hill for Men EDP 90ml")]
    rig = _run(monkeypatch, tmp_path, caplog, {ONE: feed}, split="true")
    assert _line(rig, "key_shop") and _moves(rig) == [] and waits == []


def test_ck2b_p2_5_h26_each_line_says_when_it_was_written(
    monkeypatch, tmp_path, caplog
):
    """A shop's moves are asked again on what the store held when its walk began: all
    that is not younger than the line before its own."""
    common, _fw = d09._mods()
    seconds = itertools.count()

    def clock():
        return d09.NOW + timedelta(seconds=next(seconds))

    shops = {ONE: SHOPS[ONE], TWO: SHOPS[ONE]}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="true", clock=clock)
    names = ("key_rule", "key_shop host=" + ONE, "key_shop host=" + TWO)
    times = [re.search(r" at=(\S+)", _line(rig, name))[1] for name in names]
    start, one, two = map(common.seen_at, times)
    assert d09.NOW < start < one < two


# ------------------------------------------------- where a moved listing stood
@pytest.mark.parametrize("word", ["true", "apply"])
def test_ck2b_p2_5_h27_a_move_to_the_titles_house_has_both_ids(
    monkeypatch, tmp_path, caplog, word
):
    """The id that the shop's brand gives and the one that the title's house gives: the
    first is filed in a night that counts, the second in one that files. The lines of
    every other word are as they were."""
    spelt = "fragrances|testhouse|cedar-hill-perfume-spray|EDP"
    joined = _stored(spelt, TH, "Cedar Hill EDP for Men Natural Spray")
    women, page = "ember-nine-for-women-edp", "Ember Nine for Men EDP 50ml"
    gift = "Ember Nine for Him EDP Gift Set 90ml"
    feed = [
        _listing(0, AMBER_TITLE, " Testhouse "),
        _listing(1, MEN),
        _listing(2, gift),
        _listing(3, CEDAR_MEN),
        _listing(4, page, handle=women),
    ]
    stored = STORE + [SPELT_STORED, joined]
    words = {"split": word, "join": word, "copy": "true", "stored": stored}
    rig = _run(monkeypatch, tmp_path, caplog, {TWO: feed}, **words)
    ember, own = "Testhouse: " + WOMEN, OWN_MEN.replace("~bottle", "~set")
    others = [
        ("address_stays", TH, page, women, EMBER, ember, EMBER, ember),
        ("own_gender", TH, gift, "page-2", EMBER, ember, own, None),
        ("split_by_key", TH, MEN, "page-1", EMBER, ember, SPELT)
        + ("Testhouse: Ember Nine EDP for Men Natural Spray",),
        ("join_by_key", TH, CEDAR_MEN, "page-3", CEDAR, None, spelt)
        + ("Testhouse: Cedar Hill EDP for Men Natural Spray",),
    ]
    words = [move["word"] for move in _said(rig)]
    assert words == ["own_house"] + [other[0] for other in others]
    first, *rest = [line.split(" key_move ")[1] for line in _moves(rig)]
    texts = [json.dumps(dict(zip(MOVE_FIELDS, other))) for other in others]
    assert rest == ["host=%s %s" % (TWO, text) for text in texts]
    move = _said(rig)[0]
    assert first.startswith("host=%s {" % TWO) and list(move) == MOVE_FIELDS
    told = (move["brand"], move["title"], move["address"])
    assert told == (" Testhouse ", AMBER_TITLE, "page-0")
    assert (move["from_name"], move["to_name"]) == (" Testhouse ", "Velmora")
    today = "fragrances|testhouse|amber-heath-velmora|EDP"
    assert _ids(rig)[0] == (AMBER if word == "apply" else today)
    assert (move["from_id"], move["to_id"]) == (today, AMBER)


@pytest.mark.parametrize("word, filed", [("true", []), ("apply", [AMBER])])
def test_ck2b_p2_5_h28_a_brand_that_gives_no_id_leaves_the_first_one_empty(
    monkeypatch, tmp_path, caplog, word, filed
):
    """A brand field that names no brand: today such a listing has no product."""
    shops = {TWO: [_listing(0, AMBER_TITLE, "Unknown Brand")]}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split=word, copy="true")
    moves = _said(rig)
    names = [(move["word"], move["from_name"]) for move in moves]
    assert names == [("own_house", "Unknown Brand")] and _ids(rig) == filed
    (move,) = moves
    assert (move["from_id"], move["to_id"]) == (None, AMBER)


def test_ck2b_p2_5_h29_a_second_move_starts_where_the_first_one_ends(
    monkeypatch, tmp_path, caplog
):
    """A night that files asks the rule again under the title's house: two lines with one
    title and one address, and the listing stands where the second one ends. A night that
    counts keeps the shop's brand, so there the second move is not asked."""
    title = "Amber Heath for Men EDP 100ml by Velmora"
    stored = [WOMEN_STORED, _stored(AMBER, "Velmora", "Amber Heath for Women EDP")]
    shops, words = {TWO: [_listing(0, title)]}, {"copy": "true", "stored": stored}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="apply", **words)
    moves = _said(rig)
    assert [move["word"] for move in moves] == ["own_house", "own_gender"]
    for move in moves:
        assert (move["title"], move["address"]) == (title, "page-0")
    first, second = moves
    assert second["from_id"] == AMBER and _ids(rig) == [second["to_id"]]
    assert first["to_id"] == second["from_id"], first
    counted = _run(monkeypatch, tmp_path, caplog, shops, split="true", **words)
    ids = [(move["word"], move["from_id"], move["to_id"]) for move in _said(counted)]
    assert ids == [("own_house", _ids(counted)[0], AMBER)]


def test_ck2b_p2_5_h29b_a_second_line_of_a_counting_night_starts_at_the_same_id(
    monkeypatch, tmp_path, caplog
):
    """There the rule is asked with the shop's own brand: the further line of one title
    and one address is the move under that brand, and none names the title's house."""
    title = "Amber Heath for Men EDP 100ml by Velmora"
    today = "fragrances|testhouse|amber-heath-velmora|EDP"
    women = _stored(today, TH, "Amber Heath for Women EDP by Velmora", TWO)
    words = {"copy": "true", "stored": [*STORE, women]}
    shops = {TWO: [_listing(0, title)]}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="true", **words)
    moves = _said(rig)
    assert [move["word"] for move in moves] == ["own_house", "own_gender"]
    assert {(move["title"], move["address"]) for move in moves} == {(title, "page-0")}
    own = today.replace("|EDP", "~testhouse~men~bottle|EDP")
    assert _ids(rig) == [today] and [move["to_id"] for move in moves][1] == own
    ids = [(move["from_id"], move["to_id"]) for move in moves]
    assert ids == [(today, AMBER), (today, own)]


@pytest.mark.parametrize(
    "odd, lost",
    [
        ({}, "from_id"),  # the maker of the ids breaks
        ({"brand": 7, "from_name": 7}, "from_id"),
        ({"to_name": 7}, "to_id"),
    ],
)
def test_ck2b_p2_5_h37_a_fault_while_an_id_is_made_costs_that_id_alone(
    monkeypatch, tmp_path, caplog, odd, lost
):
    """Every line of the shop goes out, and the other id stands in its own."""
    assert importlib.util.find_spec(MODULE), "the rule's module is missing"
    kb, rule = d09._mods()[0].kb_leaf(), importlib.import_module(MODULE).KeyJoin
    make, ended = kb.kb_product_id, rule.shop_ended
    today = make(TH, AMBER_TITLE)

    def broken(brand, title, *more):
        # the shop's own brand is not asked for this listing in a night that files
        if (brand, title) == (TH, AMBER_TITLE):
            raise RecursionError("invented")
        return make(brand, title, *more)

    def changed(self, ok):
        moves = ended(self, ok)
        for move in moves:
            move.update(odd if move["word"] == "own_house" else {})
        return moves

    if not odd:
        monkeypatch.setattr(kb, "kb_product_id", broken)
    monkeypatch.setattr(rule, "shop_ended", changed)
    shops = {TWO: [_listing(0, AMBER_TITLE), _listing(1, MEN)]}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="apply", copy="true")
    assert not [line for line in rig.lines if " key_rule_skipped " in line]
    assert _ids(rig) == [AMBER, OWN_MEN]
    moves = _said(rig)
    assert [move["word"] for move in moves] == ["own_house", "own_gender"]
    house, own = moves
    assert (own["from_id"], own["to_id"]) == (EMBER, OWN_MEN) and house[lost] is None
    shop = _line(rig, "key_shop host=" + TWO)
    assert _numbers(shop)["own_house"] == 1 and shop.endswith(" logged 2 of 2")
    ids = {"from_id": today, "to_id": AMBER, lost: None}
    assert {name: house[name] for name in ids} == ids


# ------------------------------------------------- the moves that all have a line
@pytest.mark.parametrize(
    "join, stored, word",
    [
        ("apply", [SPELT_STORED], "join_by_key"),
        ("apply", [WOMEN_STORED, SPELT_STORED], "split_by_key"),
        (None, [WOMEN_STORED, SPELT_STORED], "split_by_key"),
        ("true", [WOMEN_STORED, SPELT_STORED], "split_by_key"),
    ],
)
def test_ck2b_p2_5_h30_every_move_by_the_key_has_its_line(
    monkeypatch, tmp_path, caplog, join, stored, word
):
    """More of them in one shop than the rule hands out of another word."""
    shops = {ONE: _sizes(BY_KEY, 14)}
    words = {"split": "apply", "join": join, "stored": stored}
    rig = _run(monkeypatch, tmp_path, caplog, shops, **words)
    assert set(_ids(rig)) == {SPELT} and _total(rig, word) == [14]
    moves = _said(rig, ONE)
    assert {move["word"] for move in moves} == {word}
    assert sorted(m["title"] for m in moves) == sorted(BY_KEY % n for n in range(3, 17))
    for name in ("key_shop", "key_total"):
        assert _line(rig, name).endswith(" logged 14 of 14")


@pytest.mark.parametrize(
    "word, title, stored",
    [
        ("split_by_key", BY_KEY, [WOMEN_STORED, SPELT_STORED]),
        ("join_by_key", BY_KEY, [SPELT_STORED]),
        ("own_house", TO_HOUSE, [WOMEN_STORED, AMBER_STORED]),
    ],
)
def test_ck2b_p2_5_h31_other_moves_take_no_room_from_these(
    monkeypatch, tmp_path, caplog, word, title, stored
):
    """The old id of such a move stands in its line alone. So the last shop's have their
    lines, also when the other moves of the night have used up their own number."""
    _common, fw = d09._mods()
    monkeypatch.setattr(fw, "KEY_MOVE_LINES", 3)
    last = [*_sizes(title, 4), _listing(9, APART % 9)]
    shops = {ONE: _sizes(APART, 5), TWO: last}
    words = {"split": "apply", "join": "apply", "copy": "true"}
    stored = [*stored, CEDAR_STORED]
    rig = _run(monkeypatch, tmp_path, caplog, shops, stored=stored, **words)
    assert _total(rig, "own_gender", word) == [6, 4]
    assert [move["word"] for move in _said(rig, ONE)] == ["own_gender"] * 3
    assert _line(rig, "key_shop host=" + ONE).endswith(" logged 3 of 5")
    assert [move["word"] for move in _said(rig, TWO)] == [word] * 4
    assert _line(rig, "key_shop host=" + TWO).endswith(" logged 4 of 5")
    assert _line(rig, "key_total").endswith(" logged 7 of 10")


def test_ck2b_p2_5_h32_a_cut_of_their_own_room_is_never_silent(
    monkeypatch, tmp_path, caplog
):
    """One room for the three words in the whole night. What is cut there stands in the
    shop's line and in the last, and takes nothing from the other moves."""
    _common, fw = d09._mods()
    assert d09._attr(fw, "KEY_MOVE_ROOM") == 4000
    monkeypatch.setattr(fw, "KEY_MOVE_ROOM", 3)
    monkeypatch.setattr(fw, "KEY_MOVE_LINES", 4)
    both = _sizes(TO_HOUSE, 2) + _sizes(APART, 2)
    shops = {ONE: _sizes(BY_KEY, 2), TWO: both, FAR: _sizes(APART, 2)}
    stored = STORE + [SPELT_STORED, CEDAR_STORED]
    words = {"split": "apply", "join": "apply", "copy": "true", "stored": stored}
    rig = _run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _total(rig, "split_by_key", "own_house", "own_gender") == [2, 2, 4]
    ends = {host: _line(rig, "key_shop host=" + host) for host in shops}
    ends = {host: line.split(" logged ")[1] for host, line in ends.items()}
    assert ends == {ONE: "2 of 2", TWO: "3 of 4", FAR: "2 of 2"}
    assert [len(_moves(rig, host)) for host in shops] == [2, 3, 2]
    assert _line(rig, "key_total").endswith(" logged 7 of 8")


def test_ck2b_p2_5_h39_a_full_room_cuts_the_last_shops_moves_too(
    monkeypatch, tmp_path, caplog
):
    """STATED LIMIT: the first shop has more moves by the key than the room holds. A move
    to the title's house in the last shop then has no line, though the other moves have
    used nothing of their own number. The shop's line and the last one say it."""
    _common, fw = d09._mods()
    assert d09._attr(fw, "KEY_MOVE_ROOM") > 12
    monkeypatch.setattr(fw, "KEY_MOVE_ROOM", 12)
    shops = {ONE: _sizes(BY_KEY, 14), TWO: _sizes(TO_HOUSE, 1)}
    words = {"split": "apply", "join": "apply", "copy": "true"}
    stored = [*STORE, SPELT_STORED]
    rig = _run(monkeypatch, tmp_path, caplog, shops, stored=stored, **words)
    assert _total(rig, "split_by_key", "own_house", "own_gender") == [14, 1, 0]
    ends = [_line(rig, "key_shop host=" + host).split(" logged ")[1] for host in shops]
    assert ends == ["12 of 14", "0 of 1"]
    assert [len(_moves(rig, host)) for host in shops] == [12, 0]
    assert _line(rig, "key_total").endswith(" logged 12 of 15")


def test_ck2b_p2_5_h40_a_listing_of_another_brand_takes_no_place_in_that_room(
    monkeypatch, tmp_path, caplog
):
    """CONTROL: its old id stands in the new one, in front of the mark. So its line counts
    with the other moves, and there is none once their number is used up."""
    _common, fw = d09._mods()
    monkeypatch.setattr(fw, "KEY_MOVE_LINES", 3)
    birch = "fragrances|testhouse|birch-grove|EDP"
    stored = [WOMEN_STORED, CEDAR_STORED, _stored(birch, "Velmora", "Birch Grove EDP")]
    shops = {ONE: _sizes(APART, 5), TWO: [_listing(0, "Birch Grove EDP 90ml")]}
    words = {"split": "apply", "join": "apply", "stored": stored}
    rig = _run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _total(rig, "own_gender", "own_brand") == [5, 1]
    assert (len(_moves(rig, ONE)), _moves(rig, TWO)) == (3, [])
    assert _line(rig, "key_shop host=" + TWO).endswith(" logged 0 of 1")
    assert _line(rig, "key_total").endswith(" logged 3 of 6")
    alone = _run(monkeypatch, tmp_path, caplog, {TWO: shops[TWO]}, **words)
    (move,) = _said(alone)
    own = birch.replace("|EDP", "~testhouse~bottle|EDP")
    assert (move["word"], move["from_id"], move["to_id"]) == ("own_brand", birch, own)


def test_ck2b_p2_5_h33_both_kinds_of_moves_go_out_in_the_same_blocks(
    monkeypatch, tmp_path, caplog
):
    """CONTROL: one list in the rule's own order, and a wait in front of each block."""
    _common, fw = d09._mods()
    monkeypatch.setattr(fw, "KEY_MOVE_BLOCK", 2)
    waits = []

    async def sleep(seconds):
        lines = [record.getMessage() for record in caplog.records]
        if seconds:  # the bench's own fetch gives way with a wait of nothing
            waits.append((seconds, len([x for x in lines if " key_move " in x])))

    monkeypatch.setattr(fw.asyncio, "sleep", sleep)
    shops = {ONE: _sizes(BY_KEY, 3) + _sizes(APART, 2), TWO: _sizes(APART, 1)}
    stored = [WOMEN_STORED, SPELT_STORED, CEDAR_STORED]
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="true", stored=stored)
    words = [move["word"] for move in _said(rig, ONE)]
    assert words == ["own_gender", "split_by_key"] * 2 + ["split_by_key"]
    assert waits == [(1, 0), (1, 2), (1, 4), (1, 5)]


@pytest.mark.parametrize("page", ["page-a", None])
def test_ck2b_p2_5_h38_one_title_and_one_address_are_one_line(
    monkeypatch, tmp_path, caplog, page
):
    """CONTROL, STATED LIMIT: two listings of one shop. Without an address the title
    alone ties them. The counts hold both."""
    feed = [_listing(n, MEN, handle=page) for n in range(2)]
    rig = _run(monkeypatch, tmp_path, caplog, {ONE: feed}, split="true")
    assert _total(rig, "own_gender") == [2] and len(_moves(rig)) == 1
    assert _line(rig, "key_shop host=" + ONE).endswith(" logged 1 of 1")


def test_ck2b_p2_5_h12_the_products_are_read_page_by_page_in_one_order(
    monkeypatch, tmp_path, caplog
):
    common, _fw = d09._mods()
    monkeypatch.setattr(common, "PAGE_SIZE", 2)
    more = ("fragrances|velmora|night-%d|EDP", "Velmora", "Night %d EDP")
    stored = STORE + [_stored(more[0] % n, more[1], more[2] % n) for n in range(4)]
    words = {"split": "apply", "stored": stored}
    rig = _run(monkeypatch, tmp_path, caplog, SHOPS, **words)
    assert _numbers(_line(rig, "key_rule"))["products"] == 6
    reads = [q for q in rig.client.executed if q.table == "kb_products"]
    paged = [q for q in reads if q.kind() == "select" and q.arg("range")]
    ranges = [q.arg("range")[0][0] for q in paged]
    assert ranges == [(0, 1), (2, 3), (4, 5), (6, 7)]
    assert {q.arg("order")[0][0] for q in paged} == {("id",)}


def test_ck2b_p2_5_h13_a_run_that_writes_nothing_files_nothing(
    monkeypatch, tmp_path, caplog
):
    rig = _run(monkeypatch, tmp_path, caplog, SHOPS, split="apply", mode="true")
    assert not [q for q in rig.client.executed if q.kind() != "select"]
    assert _total(rig, "shops") == [1]


def test_ck2b_p2_5_h14_the_list_and_the_watch_list(monkeypatch):
    """PIN: the shops of the list (a number, no name), and the reader's job is built
    again when a file of the rule changes."""
    monkeypatch.undo()
    _common, fw = d09._mods()
    name = d09._attr(fw, "TITLE_HOUSES_FILE")
    assert name == "data/feed_walker_title_houses.json"
    hosts = json.loads((ROOT / name).read_text(encoding="utf-8"))["hosts"]
    assert len(hosts) == 2 and hosts == sorted(set(hosts))
    assert fw.title_house_hosts() == frozenset(hosts)
    deploy = json.loads((ROOT / "railway.feedwalker.json").read_text(encoding="utf-8"))
    services = ("kb_key_join", "kb_store_key", "kb_parse", "kb_text_clean")
    files = ["app/services/%s.py" % service for service in services]
    missing = {*files, name} - set(deploy["build"]["watchPatterns"])
    assert missing == set()


# ------------------------------------------------------------- beside the kept cut
@pytest.mark.usefixtures("small_pages")
@pytest.mark.parametrize("keep", [None, "true", "apply"])
def test_ck2b_p2_5_h15_the_rule_remembers_a_cut_shop_when_its_pages_are_kept(
    monkeypatch, tmp_path, caplog, keep
):
    """Kept, its rows are in the store: the next shop's listing stays with its new
    product, and its moves are counted and shown. Else nothing of it is left."""
    page = [_listing(0, MEN), _listing(1, CEDAR_MEN)]
    shops = {ONE: _pages(page, end=BUSY), TWO: _pages([_listing(0, CEDAR_MEN)])}
    words = {"split": "apply", "join": "apply", "keep": keep}
    rig = _run(monkeypatch, tmp_path, caplog, shops, **words)
    kept = keep == "apply"
    assert _ids(rig) == ([OWN_MEN, CEDAR] if kept else []) + [CEDAR]
    counts = ("shops", "listings", "own_gender", "new", "stays")
    assert _total(rig, *counts) == ([2, 3, 1, 1, 1] if kept else [1, 1, 0, 1, 0])
    assert len(_moves(rig, ONE)) == int(kept)
    line = _line(rig, "key_shop host=" + ONE)
    assert " stored=%s " % kept in line and _numbers(line)["kept"] == 2


@pytest.mark.usefixtures("small_pages")
def test_ck2b_p2_5_h15b_a_run_that_writes_nothing_says_what_would_be_kept(
    monkeypatch, tmp_path, caplog
):
    page = [_listing(0, MEN), _listing(1, CEDAR_MEN)]
    shops = {ONE: _pages(page, end=BUSY), TWO: _pages([_listing(0, CEDAR_MEN)])}
    words = {"split": "apply", "join": "apply", "keep": "apply"}
    for mode in ("apply", "true"):
        rig = _run(monkeypatch, tmp_path, caplog, shops, mode=mode, **words)
        assert _total(rig, "shops", "listings", "stays") == [2, 3, 1], mode
        assert " stored=True " in _line(rig, "key_shop host=" + ONE), mode


EMBER_PAIR = [_listing(0, MEN), _listing(1, "Ember Nine for Women EDP 100ml")]
CEDAR_PAIR = [_listing(2, CEDAR_MEN), _listing(3, "Cedar Hill for Women EDP 100ml")]
WHOLE = [EMBER_PAIR, CEDAR_PAIR, [_listing(4, "Birch Grove EDP 100ml")]]


@pytest.mark.usefixtures("small_pages")
@pytest.mark.parametrize(
    "split, pages, held",
    [
        # last night was filed by the rule too: each size counts for itself
        ("apply", WHOLE, {"holds": 4, "standing": 5, "gain": 0}),
        # last night the list had one page and was filed without the rule: more sizes
        (None, WHOLE[:1], {"rows": 4, "holds": 4, "standing": 1, "gain": 1}),
    ],
)
def test_ck2b_p2_5_h17_a_size_under_its_own_id_counts_for_itself(
    monkeypatch, tmp_path, caplog, split, pages, held
):
    shelf = Shelf()
    before = {"split": split, "shelf": shelf}
    _run(monkeypatch, tmp_path, caplog, {SHOP: _pages(*pages)}, **before)
    shelf.nights_later()
    tonight = {SHOP: _pages(*WHOLE[:2], end=BUSY)}
    words = {"split": "apply", "keep": "apply", "shelf": shelf}
    rig = _run(monkeypatch, tmp_path, caplog, tonight, **words)
    assert _held(rig) == cut._held("S1", asks=2, **held)
    assert len(_ids(rig, "kb_offers")) == 4 * held["gain"]
    assert _total(rig, "shops", "own_gender") == [held["gain"], 2 * held["gain"]]


WALLET = _listing(1, "Leather Wallet", product_type="Accessories", tags=[])


@pytest.mark.usefixtures("small_pages")
@pytest.mark.parametrize(
    "page, end, keep, shown",
    [
        # read to its end; cut, and kept
        ([_listing(0, MEN)], None, None, {OWN_MEN}),
        ([_listing(0, MEN), _listing(1, CEDAR_MEN)], BUSY, "apply", {OWN_MEN, CEDAR}),
        # cut, and not kept: the switch is off, or the page brings nothing more
        ([_listing(0, MEN), _listing(1, CEDAR_MEN)], BUSY, None, {EMBER}),
        ([_listing(0, MEN), WALLET], BUSY, "apply", {EMBER}),
    ],
)
def test_ck2b_p2_5_h18_the_old_price_of_a_moved_listing(
    monkeypatch, tmp_path, caplog, page, end, keep, shown
):
    """It stands where it was filed and is never touched again. The stored price step
    leaves it out once the shop's next reading is written, a kept cut too, and else after
    its seven days, as it does with every price that a shop no longer has."""
    shelf = Shelf()
    _run(monkeypatch, tmp_path, caplog, {SHOP: [_listing(0, MEN)]}, shelf=shelf)
    shelf.nights_later()
    old = dict(shelf.rows[0])
    assert old["variant_id"] == EMBER + "|100"
    assert _shown(monkeypatch, shelf) == {EMBER}
    words = {"split": "apply", "keep": keep, "shelf": shelf}
    shops = {SHOP: _pages(page, end=end)}
    rig = _run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _total(rig, "shops") == [int(EMBER not in shown)]
    assert shelf.rows[0] == old
    kinds = {q.kind() for q in rig.client.executed if q.table == "kb_offers"}
    assert kinds <= {"upsert"}
    assert _shown(monkeypatch, shelf) == shown
    shelf.nights_later(6)
    assert EMBER not in _shown(monkeypatch, shelf)


@pytest.mark.parametrize(
    "split, join, filed",
    [(None, None, EMBER), ("true", "true", EMBER), ("apply", "true", OWN_MEN)],
)
def test_ck2b_p2_5_h34_the_next_written_reading_undoes_a_night(
    monkeypatch, tmp_path, caplog, split, join, filed
):
    """CONTROL: both switches absent, or at the word that counts. The shop's next reading
    that is written files the listing as before the rule, a failed one changes nothing.
    The product with a mark stays, and its price grows old. The join switch alone at
    that word does not bring this listing back: it was set apart, not joined."""
    shelf, shops = Shelf(), {SHOP: [_listing(0, MEN)]}
    words = {"split": "apply", "join": "apply", "shelf": shelf}
    _run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _shown(monkeypatch, shelf) == {OWN_MEN}
    words = {"split": split, "join": join, "shelf": shelf}
    shelf.nights_later()
    failed = _run(monkeypatch, tmp_path, caplog, {SHOP: BUSY}, **words)
    assert _ids(failed) == [] and _shown(monkeypatch, shelf) == {OWN_MEN}
    shelf.nights_later()
    old = dict(shelf.rows[0])
    rig = _run(monkeypatch, tmp_path, caplog, shops, **words)
    assert _ids(rig) == [filed] and _shown(monkeypatch, shelf) == {filed}
    assert OWN_MEN in shelf.products
    assert (shelf.rows[0] == old) == (filed == EMBER)
    assert old["variant_id"] == OWN_MEN + "|100"
    for one in (failed, rig):
        assert "delete" not in {query.kind() for query in one.client.executed}


# ------------------------------------------------------- the other ends of a walk
@pytest.mark.parametrize(
    "word, mode, shops",
    [("true", "apply", 1), ("apply", "apply", 2), ("true", "true", 2)],
)
def test_ck2b_p2_5_h19_a_further_reader_that_only_counts(
    monkeypatch, tmp_path, caplog, word, mode, shops
):
    """In a run that writes, the rows of a further reader on "true" are dropped, so the
    next shop's listing is the new one. In a run that writes nothing it counts too."""
    _common, fw = d09._mods()
    flag, name = fw.EXTRA_READERS["zid"]
    listing = _listing(0, CEDAR_MEN)

    async def walk(found, _asks, now, origin, currency, reader):
        reader.map_shopify(found, origin, listing, currency, now)

    monkeypatch.setattr(d09._mod(name), "walk", walk)
    monkeypatch.setenv(flag, word)
    words = {"split": "apply", "join": "apply", "mode": mode, "kinds": {ONE: "zid"}}
    feeds = {ONE: [], TWO: [listing]}
    rig = _run(monkeypatch, tmp_path, caplog, feeds, **words)
    counts = _total(rig, "shops", "listings", "new", "stays")
    assert counts == [shops, shops, 1, shops - 1]


def test_ck2b_p2_5_h20_a_house_that_gives_no_id_loses_no_listing(
    monkeypatch, tmp_path, caplog
):
    """A perfume that is called after its house alone has no id under that house: it
    stays under the shop's own brand, as today. The other one goes to its house."""
    feed = [
        _listing(0, "Testhouse Pour Homme EDT 100ml by Testhouse", "Velmora"),
        _listing(1, "Ember Nine EDP 100ml by Testhouse", "Velmora"),
    ]
    rig = _run(monkeypatch, tmp_path, caplog, {TWO: feed}, split="apply", copy="true")
    found = [(row["id"], row["brand"]) for row in rig.client.rows("kb_products")]
    alone = "fragrances|velmora|testhouse|EDT"
    assert found == [(alone, "Velmora"), (EMBER, TH)]
    assert "no_identity" not in rig.report["hosts"][0]["counts"]
    # and a count says the same of both
    words = {"split": "true", "copy": "true"}
    counted = _run(monkeypatch, tmp_path, caplog, {TWO: feed}, **words)
    for one in (rig, counted):
        assert _total(one, "own_house", "own_house_unsure") == [1, 1]


@pytest.mark.parametrize("page", [["a", "b"], {"a": 1}, 7, None])
def test_ck2b_p2_5_h35_a_page_address_that_is_no_text(
    monkeypatch, tmp_path, caplog, page
):
    """CONTROL: the listing goes to the title's house all the same, and has its line."""
    shops = {TWO: [_listing(0, AMBER_TITLE, handle=page)]}
    rig = _run(monkeypatch, tmp_path, caplog, shops, split="apply", copy="true")
    assert _total(rig, "own_house", "own_house_unsure") == [1, 0]
    assert _ids(rig) == [AMBER]
    lines = [(move["word"], move["address"]) for move in _said(rig)]
    assert lines == [("own_house", page)]


def test_ck2b_p2_5_h25_a_title_that_breaks_the_rule_costs_nothing(
    monkeypatch, tmp_path, caplog
):
    """The shop's rows are today's, and its walk goes on."""
    assert importlib.util.find_spec(MODULE), "the rule's module is missing"
    today = _run(monkeypatch, tmp_path, caplog, SHOPS)
    store_key = importlib.import_module("app.services.kb_store_key")
    parse = store_key.parse_listing

    def broken(brand, title):
        if title == MEN:
            raise RecursionError("invented")
        return parse(brand, title)

    monkeypatch.setattr(store_key, "parse_listing", broken)
    for word in ("true", "apply"):
        rig = _run(monkeypatch, tmp_path, caplog, SHOPS, split=word, join=word)
        assert _tables(rig) == _tables(today) and rig.report == today.report, word
        assert _total(rig, "shops", "listings", "fault") == [1, 2, 1], word


def test_ck2b_p2_5_h21_a_fault_in_a_shops_lines_never_ends_the_run(
    monkeypatch, tmp_path, caplog
):
    assert importlib.util.find_spec(MODULE), "the rule's module is missing"

    def broken(*_args):
        raise KeyError("invented")

    rule = importlib.import_module(MODULE).KeyJoin
    monkeypatch.setattr(rule, "shop_ended", broken)
    feed = [_listing(0, MEN)]
    rig = _run(monkeypatch, tmp_path, caplog, {ONE: feed, TWO: feed}, split="apply")
    assert _ids(rig) == [OWN_MEN, OWN_MEN]
    skipped = [line for line in rig.lines if " key_rule_skipped " in line]
    ends = [line.split(" key_rule_skipped ")[1] for line in skipped]
    assert ends == ["host=%s (KeyError)" % host for host in (ONE, TWO)]
