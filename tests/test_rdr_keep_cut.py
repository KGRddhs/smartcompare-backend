"""RDR-KEEP: a shop whose reading is cut short keeps the pages it has, where the app can
show more sizes from them than it still can without them.

Switch ENABLE_FEED_WALKER_KEEP_CUT, off by default, with a dry mode that only logs. The
bench is that of tests/test_rdr_retry.py. Every shop and every product is invented.
"""

import ast
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)
import pytest

from tests import test_rdr_retry as rty

KEEP = "ENABLE_FEED_WALKER_KEEP_CUT"
CHECK = {"cf-mitigated": "challenge"}
HTML = {"content-type": "text/html"}
AWAY = {"location": "https://elsewhere.example.test/products.json?page=3"}
ROBOTS = '<meta name="robots" content="noindex"><p>too many requests</p>'
SCRIPT = '<script src="/cdn-cgi/challenge-platform/x.js"></script><p>wait</p>'
MINUTE, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)


class Store:
    """The prices the store holds. It answers the unit's two questions as the real one
    does and lets every other call through to the bench's client."""

    def __init__(self, rows=(), mute=0, fails=False):
        # the ids run against the order in which the rows are given
        self.rows = [{"id": "%04d" % (9999 - n), **row} for n, row in enumerate(rows)]
        self.mute, self.fails, self.asked = mute, fails, []


class Table:
    def __init__(self, store, plain):
        self.store, self.plain = store, plain

    def __getattr__(self, name):
        return getattr(self.plain, name)

    def select(self, columns):
        from app.services import stored_price_fallback as spf

        if columns not in ("last_seen", spf.SV0_OFFER_COLUMNS):
            return self.plain.select(columns)
        return Question(self.store, columns.split(","))


class Question:
    def __init__(self, store, columns):
        self.store, self.columns = store, columns
        self.rows, self.sorted_by = store.rows, None

    def _only(self, test):
        self.rows = [row for row in self.rows if test(row)]
        return self

    def eq(self, column, value):
        if column == "merchant_id":
            self.store.asked.append(value)
        return self._only(lambda row: row[column] == value)

    def gte(self, column, value):
        start = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return self._only(lambda row: datetime.fromisoformat(row[column]) >= start)

    def order(self, column, desc=False):
        self.rows = sorted(self.rows, key=lambda row: row[column], reverse=desc)
        self.sorted_by = column
        return self

    def limit(self, most):
        self.rows = self.rows[:most]
        return self

    def range(self, first, last):
        if self.sorted_by != "id":
            raise ValueError("pages without an order")
        self.rows = self.rows[first : last + 1]
        return self

    def execute(self):
        if self.store.fails:
            raise RuntimeError("invented")
        data = [{name: row.get(name) for name in self.columns} for row in self.rows]
        mute = len(self.store.asked) == self.store.mute
        return SimpleNamespace(data=None if mute else data)


@pytest.fixture
def go(monkeypatch, tmp_path, caplog):
    """One run of the reader over a world of shops whose full page has two products."""
    d09 = rty._d09()
    fw, plain = d09._mods()[1], d09.FakeClient.table
    monkeypatch.setattr(fw, "SHOPIFY_PAGE", 2)
    monkeypatch.setattr(fw, "WOO_PAGE", 2)

    def run(world, keep=None, retry=None, store=None, **more):
        store = Store() if store is None else store

        def table(client, name):
            made = plain(client, name)
            return Table(store, made) if name == "kb_offers" else made

        monkeypatch.setattr(d09.FakeClient, "table", table)
        more.setdefault("main", "apply")
        extra = ((KEEP, keep),) + rty.ONE_PROBE + more.pop("extra", ())
        return rty._go(monkeypatch, tmp_path, caplog, world, retry, extra=extra, **more)

    return run


def _woo(number, host):
    d09 = rty._d09()
    name = d09._shop_product(number)["title"]
    link = "https://%s/product/amber-%d/" % (host, number)
    return d09._woo_product(name=name, permalink=link, id=number)


def _shops(*spec):
    """Shops whose list has two full pages and an empty third one; ``spec``: (label, the
    pages that answer otherwise). A label with W is a WooCommerce shop."""

    def build():
        d09, merchants, routes = rty._d09(), [], {}
        for rank, (label, otherwise) in enumerate(spec, 1):
            host, woo = rty._h(label), label.startswith("W")
            page = d09._woo_page if woo else d09._shop_page
            made = [
                _woo(rank * 10 + n, host) if woo else d09._shop_product(rank * 10 + n)
                for n in range(4)
            ]
            pages = {1: page(made[:2]), 2: page(made[2:]), 3: page([]), **otherwise}

            def answer(url, pages=pages):
                given = pages[int(url.rsplit("page=", 1)[1])]
                return given(url) if callable(given) else given

            kind = rty.WOO if woo else "shopify"
            merchants.append(d09._merchant(host, mechanism=kind, rank=rank))
            path = "/wp-json" if woo else "/products.json"
            routes[rty._origin(label) + path] = answer
            routes[rty._origin(label) + "/meta.json"] = rty._hra()._meta()
        return merchants, routes

    return build


CUT = _shops(("S1", {3: rty._no(None)}))


def _aged(*ages, label="S1", size="edp|100", **more):
    """Stored prices of one shop by their age: each of another perfume, in stock and with
    no old price."""
    row = {
        "merchant_id": rty._h(label),
        "canonical_url": "https://%s/p" % rty._h(label),
    }
    row.update(market="BH", observed_currency="BHD", evidence_rung="expected_missing")
    row.update(amount=10.0, in_stock=True, list_vs_sale="unknown")
    row.update(more)
    now, named = rty._d09().NOW, "invented|scent-%d|%s"
    return [
        {"last_seen": (now - age).isoformat(), **row, "variant_id": named % (n, size)}
        for n, age in enumerate(ages)
    ]


def _writes(run):
    return rty._hra()._db_calls(run.rig)


def _written(run):
    return len(run.rig.client.rows("kb_offers"))


def _lines(run):
    """The unit's own lines, without the reader's prefix."""
    head = run.prefix + " "
    return [m[len(head) :] for m in run.msgs if m.startswith(head + "keep_cut")]


def _others(run, totals=True):
    """Every other line; without ``totals`` the run's own sums are left out, which count
    the perfumes of the shops that stand."""
    lines = [m for m in run.msgs if not m.startswith(run.prefix + " keep_cut")]
    return [m for m in lines if totals or " totals " not in m]


def _held(label, end="wait", pages=2, holds=4, standing=0, gain=1, asks=1, **more):
    rows, twice = more.get("rows", holds), more.get("twice", 0)
    said = "keep_cut host=%s end=%s pages=%d " % (rty._h(label), end, pages)
    said += "rows=%d holds=%d twice=%d " % (rows, holds, twice)
    return said + "standing=%d gain=%d asks=%d" % (standing, gain, asks)


def _total(hosts, gain, holds):
    return "keep_cut_total hosts=%d gain=%d holds=%d" % (hosts, gain, holds)


NOTHING = _total(0, 0, 0)


# ------------------------------------------------------------------------ what is kept
@pytest.mark.parametrize("label", ["S1", "W1"])
@pytest.mark.parametrize(
    "last, reason, end",
    [
        (rty._no(None), "throttled", "wait"),
        (rty._no(60), "throttled", "wait"),
        ((429, HTML, "<html>slow down</html>"), "throttled", "wait"),
        ((429, HTML, SCRIPT), "throttled", "wait"),
        ((429, HTML, ROBOTS), "throttled", "wait"),
        (rty._no(None, 503), "throttled", "wait"),
        (rty._no(None, 500), "bad_feed", "error"),
        ((502, HTML, "<html>bad gateway</html>"), "bad_feed", "error"),
        (rty._no(None, 599), "bad_feed", "error"),
        (rty._fail, "bad_feed", "silent"),
    ],
)
def test_k01_the_pages_before_a_cut_are_written(go, label, last, reason, end):
    cut, full = _shops((label, {3: last})), _shops((label, {}))
    before, whole, run = go(cut), go(full), go(cut, "apply")
    assert _writes(run) == _writes(whole) != _writes(before)
    assert run.report["ranking"] == whole.report["ranking"] != []
    assert before.report["ranking"] == []
    # the shop's own entry, the requests and the waits are those of the run without it
    assert run.report["hosts"] == before.report["hosts"]
    assert run.reason(label, "k01") == reason
    assert run.rig.fetches == before.rig.fetches
    assert run.rig.sleeps == before.rig.sleeps
    assert _others(run, totals=False) == _others(before, totals=False)
    held = [_held(label, end), _total(1, 1, 4)]
    assert _lines(run) == ["keep_cut mode=apply"] + held and _lines(before) == []


@pytest.mark.parametrize("last, end", [(rty._no(None), "wait"), (rty._fail, "silent")])
def test_k02_a_cut_at_the_second_page(go, last, end):
    run = go(_shops(("S1", {2: last})), "apply")
    assert _lines(run)[1:] == [_held("S1", end, pages=1, holds=2), _total(1, 1, 2)]
    assert _written(run) == 2


def test_k03_every_shop_for_itself(go):
    world = (("S1", {3: rty._no(None)}), ("S2", {}), ("S3", {1: rty._no(None)}))
    world += (("W4", {2: rty._fail}), ("S5", {3: (403, {}, "")}))
    world += (("S6", {3: rty._no(None)}),)
    store = Store(_aged(*[DAY] * 9, label="S6"))
    run = go(_shops(*world), "apply", store=store)
    held = [_held("S1"), _held("W4", "silent", 1, 2)]
    held.append(_held("S6", standing=9, gain=0, asks=2))
    assert _lines(run)[1:] == held + [_total(3, 2, 6)]
    said = [run.reason(label, "k03") for label, _ in world]
    ends = ["throttled", "ok", "throttled", "bad_feed", "bad_feed", "throttled"]
    assert said == ends
    shops = {row["merchant_id"] for row in run.rig.client.rows("kb_offers")}
    assert shops == {rty._h(label) for label in ("S1", "S2", "W4")}
    assert set(store.asked) == {rty._h(label) for label in ("S1", "W4", "S6")}


def test_k04_the_sizes_that_can_be_shown_are_counted(go):
    """Ten products: 0 is no perfume, 1 has an old price too, 2 is listed twice, 3 is sold
    out, 4 is listed at two prices, 5 has no size, and of 6 the second one is sold out.
    """
    d09 = rty._d09()
    made = [d09._shop_product(n) for n in (0, 1, 2, 3, 4, 2, 4, 5, 6, 6)]
    made[0].update(title="Leather Wallet", product_type="Accessories", tags=[])
    for product in (made[1], made[3]):
        product["variants"][0]["compare_at_price"] = "60.000"
    for number in (3, 9):
        made[number]["variants"][0]["available"] = False
    for number in (5, 6, 9):
        made[number]["handle"] = "again-%d" % number
    made[6]["variants"][0]["price"] = "39.000"
    made[7]["title"] = made[7]["title"].replace(" 100ml", "")
    made[7]["variants"][0]["title"] = "Default Title"
    first, second = d09._shop_page(made[:5]), d09._shop_page(made[5:])
    run = go(_shops(("S1", {1: first, 2: second, 3: rty._no(None)})), "apply")
    entry = run.report["hosts"][0]
    assert [entry[key] for key in ("products", "kept", "offers")] == [10, 9, 11]
    assert _lines(run)[1:] == [_held("S1", holds=2, rows=11), _total(1, 1, 2)]


# ---------------------------------------------- only where it brings more than it hides
OLD, SALE = {"list_vs_sale": "list"}, {"list_vs_sale": "sale", "amount": 9.0}
GONE = 7 * DAY - HOUR + MINUTE
STANDING = pytest.mark.parametrize(
    "rows, standing",
    [
        ([], 0),
        (_aged(*[2 * DAY] * 3), 3),
        (_aged(*[2 * DAY] * 4), 4),
        (_aged(*[2 * DAY] * 5, **SALE), 5),
        # a whole reading earlier in the same night
        (_aged(*[2 * HOUR] * 3), 3),
        (_aged(*[2 * HOUR] * 4), 4),
        # out of their seven days within the hour
        (_aged(*[6 * DAY + 20 * HOUR] * 5), 5),
        (_aged(*[GONE - MINUTE] * 5), 5),
        (_aged(*[GONE] * 5), 0),
        (_aged(*[GONE - HOUR] * 2, *[GONE] * 5), 2),
        # hidden already, behind the shop's newest reading
        (_aged(*[DAY] * 3, DAY + 6 * HOUR), 4),
        (_aged(*[DAY] * 3, *[DAY + 6 * HOUR + MINUTE] * 5), 3),
        (_aged(*[5 * DAY] * 5, DAY), 1),
        (_aged(*[5 * DAY] * 5) + _aged(DAY, in_stock=False), 0),
        (_aged(*[5 * DAY] * 5) + _aged(DAY, **OLD), 0),
        # sizes that the app does not show: sold out, no size, no strength, no price
        (_aged(*[DAY] * 5, in_stock=False), 0),
        (_aged(*[DAY] * 5, in_stock=None), 0),
        (_aged(*[DAY] * 5, size="edp|-"), 0),
        (_aged(*[DAY] * 5, size="-|100"), 0),
        (_aged(*[DAY] * 5, amount=9999.0), 0),
        # a sale beside its old price is one price
        (_aged(*[DAY] * 5, **OLD) + _aged(*[DAY] * 2, **SALE), 2),
        (_aged(*[DAY] * 3) + _aged(DAY, list_vs_sale="sale"), 3),
        (_aged(*[DAY] * 3) + _aged(DAY, **OLD), 3),
        (_aged(DAY, **OLD) + _aged(*[DAY] * 3), 3),
        # two prices for one size are none, sold out or not
        (_aged(*[DAY] * 3) + _aged(DAY, amount=12.0), 2),
        (_aged(*[DAY] * 3) + _aged(DAY, amount=12.0, in_stock=False), 2),
        (_aged(*[DAY] * 3) + _aged(DAY, **OLD) + _aged(DAY, **SALE), 2),
    ],
)


@STANDING
def test_k05_a_cut_is_written_where_it_brings_more(go, rows, standing):
    store = Store(rows + _aged(*[HOUR] * 9, label="S2"))
    gain = int(standing < 4)
    for mode, writes in (("true", 0), ("apply", 4 * gain)):
        run = go(CUT, mode, store=store)
        held = _held("S1", standing=standing, gain=gain, asks=2 if rows else 1)
        assert _lines(run)[1:] == [held, _total(1, gain, 4 * gain)]
        assert _written(run) == writes
    assert set(store.asked) == {rty._h("S1")}
    assert len(store.asked) == (4 if rows else 2)


def _step_shows(monkeypatch, rows):
    """The sizes that the stored price step itself shows from these prices, an hour on.
    That it never shows one without millilitres or strength is decided earlier in the
    step, so by the id here."""
    from app.services import deny_hosts
    from app.services import stored_price_fallback as spf

    host, now = rty._h("S1"), rty._d09().NOW
    monkeypatch.setattr(spf, "SV0_NOT_BEFORE", now - 99 * DAY)
    monkeypatch.setattr(spf, "_address_reason", lambda *a: (None, ()))
    shop = {"country": "BH", "currency_hint": "BHD", "status": "live", "deny": False}
    shop["tos"] = {"verdict": "allowed"}
    ctx = {"now": now + HOUR, "ask": None, "groups": ()}
    ctx.update(no_house=False, word_rule=False)
    offers, shown = [spf._parse_offer(row) for row in Store(rows).rows], set()
    newest = {host: max((offer["seen"] for offer in offers), default=None)}
    for size in {offer["variant_id"] for offer in offers}:
        if "|-" not in size:
            ctx["rows_by_variant"] = {size: {"head": (), "whole": ()}}
            group = [offer for offer in offers if offer["variant_id"] == size]
            asked = (None, deny_hosts, group, {host: shop}, newest, ctx)
            if spf._offer_verdict(*asked)[0] is not None:
                shown.add(size)
    return shown


def _new_prices(run):
    """What the run wrote, as the store gives it back: with the amount as a number."""
    rows = run.rig.client.rows("kb_offers")
    return [{**row, "amount": float(row["amount"])} for row in rows]


@STANDING
def test_k05b_the_stored_price_step_shows_as_many(monkeypatch, rows, standing):
    assert len(_step_shows(monkeypatch, rows)) == standing


@STANDING
def test_k05c_the_app_never_shows_fewer_than_without_it(
    go, monkeypatch, rows, standing
):
    run = go(CUT, "apply", store=Store(rows))
    after = _step_shows(monkeypatch, rows + _new_prices(run))
    assert len(after) >= max(4, standing)


def test_k05d_single_prices_give_way_to_more_others(go, monkeypatch):
    rows = _aged(*[DAY] * 3)
    run = go(CUT, "apply", store=Store(rows))
    before = _step_shows(monkeypatch, rows)
    after = _step_shows(monkeypatch, rows + _new_prices(run))
    assert (len(before), len(after), before & after) == (3, 4, set())


def _sale(rows):
    """A second listing of each: on sale, beside its old price."""
    old = [{**row, "list_vs_sale": "list"} for row in rows]
    low = [{**row, "list_vs_sale": "sale", "amount": row["amount"] - 1} for row in rows]
    return low + old


def _twice(rows):
    return rows + _sale(rows)


def _twice_one_sold_out(rows):
    return rows + [{**row, "in_stock": False} for row in _sale(rows)]


def _tonights(go, age=DAY, **more):
    """The four prices of the cut shop's two pages, as an earlier night stored them."""
    seen = (rty._d09().NOW - age).isoformat()
    rows = _new_prices(go(CUT, "apply"))
    return [{**row, "last_seen": seen, **more} for row in rows]


@pytest.mark.parametrize(
    "doubled, others",
    [(4, 3), (4, 0), (3, 1), (3, 0), (2, 1), (1, 3), (1, 0), (0, 4), (0, 3)],
)
def test_k05f_a_size_that_stands_at_two_prices_is_no_gain(
    go, monkeypatch, doubled, others
):
    """The app shows neither of its two prices. Tonight's pages hold one of them, so with
    one such size among them nothing is written, however many others they bring."""
    four = _tonights(go)[:doubled]
    rows = _twice(four) + _aged(*[DAY] * others)
    assert len(_step_shows(monkeypatch, rows)) == others
    run = go(CUT, "apply", store=Store(rows))
    holds, gain = 4 - doubled, int(not doubled and others < 4)
    held = _held(
        "S1", holds=holds, standing=others, gain=gain, asks=2, rows=4, twice=doubled
    )
    assert _lines(run)[1:] == [held, _total(1, gain, gain * holds)]
    assert _written(run) == 4 * gain


@pytest.mark.parametrize(
    "more, make, standing, twice",
    [
        # one price: crossed out, beside its sale, or sold out
        ({"list_vs_sale": "list"}, list, 0, 0),
        ({}, _sale, 4, 0),
        ({"in_stock": False}, list, 0, 0),
        # two prices: one of them or both sold out, or out of their seven days
        ({}, _twice_one_sold_out, 0, 4),
        ({"in_stock": False}, _twice, 0, 4),
        ({"age": GONE}, _twice, 0, 0),
    ],
)
def test_k05g_only_two_prices_that_stand_are_left_out(go, more, make, standing, twice):
    run = go(CUT, "true", store=Store(make(_tonights(go, **more))))
    holds = 4 - twice
    gain = int(standing < holds)
    held = _held(
        "S1", holds=holds, standing=standing, gain=gain, asks=2, rows=4, twice=twice
    )
    assert _lines(run)[1:] == [held, _total(1, gain, gain * holds)]


def test_k05i_two_prices_of_a_size_on_another_page_hold_nothing_back(go):
    run = go(CUT, "apply", store=Store(_twice(_aged(DAY, DAY))))
    held = _held("S1", standing=0, gain=1, asks=2)
    assert _lines(run)[1:] == [held, _total(1, 1, 4)] and _written(run) == 4


@pytest.mark.parametrize(
    "plain, sale, again, twice",
    [
        # last night's kept pages do not reach a size that the whole list has twice
        (2 * DAY, 2 * DAY, False, 1),
        # nearly out of its seven days
        (GONE - MINUTE, GONE - MINUTE, False, 1),
        # its two listings were read hours apart, as the stored price step allows
        (2 * DAY, 2 * DAY + 6 * HOUR, False, 1),
        (2 * DAY + 6 * HOUR, 2 * DAY, False, 1),
        (2 * DAY, 2 * DAY + 6 * HOUR + MINUTE, False, 0),
        # read at one price since then, or out of its seven days
        (None, 2 * DAY, True, 0),
        (GONE, GONE, False, 0),
    ],
)
def test_k05j_kept_pages_do_not_hide_a_size_at_two_prices(
    go, plain, sale, again, twice
):
    now, (first, _, third, _) = rty._d09().NOW, _tonights(go)
    small = {**third, "variant_id": third["variant_id"].rsplit("|", 1)[0] + "|50"}
    listings = [(third, plain)] * (plain is not None)
    listings += [(row, sale) for row in _sale([third])]
    rows = [{**row, "last_seen": (now - age).isoformat()} for row, age in listings]
    rows += [first, small] + [third] * again
    run = go(CUT, "apply", store=Store(rows))
    holds, standing, gain = 4 - twice, 2 + again, 1 - twice
    held = _held(
        "S1", holds=holds, standing=standing, gain=gain, asks=2, rows=4, twice=twice
    )
    assert _lines(run)[1:] == [held, _total(1, gain, gain * holds)]
    assert _written(run) == 4 * gain


@pytest.mark.parametrize(
    "tonight, before, twice",
    [
        ({"available": False}, _twice, 1),
        ({"available": False}, list, 0),
        ({"available": None}, _twice, 1),
        ({"compare_at_price": "60.000"}, _twice, 1),
        ({"price": "39.000"}, _twice, 0),
    ],
)
def test_k05k_one_of_two_prices_on_tonights_pages(go, tonight, before, twice):
    """Sold out tonight: a kept page would hide that the shop has it at two prices, and
    after another cut night the app would show one of them. On sale tonight: the same.
    At both prices tonight, the last case: nothing is hidden."""
    d09, (first, _, third, _) = rty._d09(), _tonights(go, age=2 * DAY)
    made = [d09._shop_product(n) for n in (13, 12)]
    if "price" in tonight:
        made += [d09._shop_product(12, handle="again")]
    made[-1]["variants"][0].update(tonight)
    world = _shops(("S1", {2: d09._shop_page(made), 3: rty._no(None)}))
    run = go(world, "apply", store=Store([first] + before([third])))
    rows = 2 + len(made) + ("compare_at_price" in tonight)
    standing, gain = 1 + (before is list), 1 - twice
    held = _held(
        "S1", holds=3, standing=standing, gain=gain, asks=2, rows=rows, twice=twice
    )
    assert _lines(run)[1:] == [held, _total(1, gain, 3 * gain)]
    assert _written(run) == rows * gain


@pytest.mark.parametrize(
    "days, age, standing",
    [
        ("14", 10 * DAY, 4),
        ("14", 14 * DAY - HOUR - MINUTE, 4),
        ("14", 14 * DAY - HOUR + MINUTE, 0),
        # never under the app's own seven days, and those without a usable number
        ("3", 5 * DAY, 4),
        ("", 5 * DAY, 4),
        ("", 8 * DAY, 0),
        ("two weeks", 8 * DAY, 0),
    ],
)
def test_k05l_the_days_that_a_price_can_be_shown(go, days, age, standing):
    """The app may come to show older prices. The reader's number then goes up first."""
    store = Store(_aged(*[age] * 4))
    run = go(CUT, "apply", store=store, extra=(("FEED_WALKER_KEEP_DAYS", days),))
    gain = int(standing < 4)
    held = _held("S1", standing=standing, gain=gain, asks=2)
    assert _lines(run)[1:] == [held, _total(1, gain, 4 * gain)]


@pytest.mark.parametrize("days, twice", [("14", 1), ("", 0)])
def test_k05m_two_prices_count_as_long_as_the_app_can_show_them(go, days, twice):
    store = Store(_twice(_tonights(go, age=10 * DAY)[:1]))
    run = go(CUT, "apply", store=store, extra=(("FEED_WALKER_KEEP_DAYS", days),))
    holds, gain = 4 - twice, 1 - twice
    held = _held("S1", holds=holds, gain=gain, asks=2, rows=4, twice=twice)
    assert _lines(run)[1:] == [held, _total(1, gain, gain * holds)]


def test_k05h_a_first_page_does_not_win_over_the_whole_list(go, monkeypatch):
    """Two nights of a shop that lists two bottles twice: on its first page at the full
    price, on its second page on sale. The second night is cut behind the first page."""
    d09 = rty._d09()
    made = [d09._shop_product(n) for n in (1, 2, 1, 2, 3)]
    for product in made[2:4]:
        variant = product["variants"][0]
        product["handle"] += "-sale"
        variant.update(compare_at_price=variant["price"], price="19.000")
    pages = {1: made[:2], 2: made[2:4], 3: made[4:], 4: []}
    pages = {number: d09._shop_page(page) for number, page in pages.items()}
    rows = _new_prices(go(_shops(("S1", pages)), "apply"))
    rows = [{**row, "last_seen": (d09.NOW - DAY).isoformat()} for row in rows]
    assert len(rows) == 7 and len(_step_shows(monkeypatch, rows)) == 1
    cut = _shops(("S1", {**pages, 2: rty._no(None)}))
    run = go(cut, "apply", store=Store(rows))
    held = _held("S1", pages=1, holds=0, standing=1, gain=0, asks=2, rows=2, twice=2)
    assert _lines(run)[1:] == [held, _total(1, 0, 0)] and _written(run) == 0


def test_k05e_what_was_not_read_is_not_touched(go):
    """Stored prices from pages that tonight did not reach: the run writes what it writes
    for a shop that has the pages read and no more, and it takes nothing away."""
    run = go(CUT, "apply", store=Store(_aged(*[DAY] * 3)))
    whole = go(_shops(("S1", {})))
    assert _writes(run) == _writes(whole)
    calls = [call for call in _writes(run) if call[0] != "kb_merchants"]
    sent = json.dumps(calls, default=str)
    assert "scent-" not in sent and '"upsert"' in sent
    assert not any('"%s"' % word in sent for word in ("update", "delete", "insert"))


@pytest.mark.parametrize("number, questions", [(3, 3), (4, 4), (5, 4)])
def test_k06_a_large_shop_is_read_to_its_end(go, monkeypatch, number, questions):
    monkeypatch.setattr(rty._d09()._mods()[0], "PAGE_SIZE", 2)
    store = Store(_aged(*[DAY] * number))
    run = go(CUT, "true", store=store)
    held = _held("S1", standing=number, gain=int(number < 4), asks=questions)
    assert held in _lines(run) and len(store.asked) == questions


@pytest.mark.parametrize(
    "store, error, asks",
    [
        ({"fails": True}, "RuntimeError", 1),
        ({"rows": _aged(DAY), "mute": 1}, "TypeError", 1),
        ({"rows": _aged(DAY), "mute": 2}, "TypeError", 2),
        ({"rows": _aged(DAY, canonical_url=None)}, "TypeError", 2),
        ({"rows": _aged(DAY, last_seen="x")}, "TypeError", 1),
    ],
)
def test_k07_a_store_that_does_not_answer(go, store, error, asks):
    world = _shops(("S1", {3: rty._no(None)}), ("S2", {}))
    before, run = go(world), go(world, "apply", store=Store(**store))
    assert _writes(run) == _writes(before) and _others(run) == before.msgs
    unread = "keep_cut_unread host=%s (%s)" % (rty._h("S1"), error)
    held = [unread, _held("S1", standing=-1, gain=0, asks=asks), _total(1, 0, 0)]
    assert _lines(run)[1:] == held


def test_k07b_a_count_of_our_own_that_fails(go, monkeypatch):
    from app.services import stored_price_fallback as spf

    def broken(rows):
        raise KeyError("invented")

    monkeypatch.setattr(spf, "_collision", broken)
    store = Store()
    run = go(CUT, "apply", store=store)
    held = _held("S1", holds=-1, standing=-1, gain=0, asks=0, rows=4)
    unread = "keep_cut_unread host=%s (KeyError)" % rty._h("S1")
    assert _lines(run)[1:] == [unread, held, _total(1, 0, 0)]
    assert _written(run) == 0 and store.asked == []


# ----------------------------------------------------------------- what is not kept
@pytest.mark.parametrize(
    "otherwise",
    [
        {1: rty._no(None)},
        {1: rty._no(None, 503)},
        {1: rty._fail},
        *({3: (n, {}, "")} for n in (302, 400, 401, 402, 403, 404, 410, 430, 451, 499)),
        {3: (600, {}, "")},
        {3: (999, {}, "")},
        {3: (200, CHECK, "<html>wait</html>")},
        {3: (403, CHECK, "<html>wait</html>")},
        {3: (301, AWAY, "")},
        {3: lambda url: (302, {"location": url}, "")},
        {3: (200, {}, "<html>no list</html>")},
        {3: (200, {}, '{"error": 1}')},
        {3: (200, {}, '{"products": [{"id": 1')},
        {},
    ],
)
def test_k08_every_other_end_is_as_before(go, otherwise):
    world, store = _shops(("S1", otherwise), ("S2", {})), Store()
    before, run = go(world), go(world, "apply", store=store)
    assert rty._snap(run, records=False) == rty._snap(before, records=False)
    assert _others(run) == before.msgs and store.asked == []
    assert _lines(run) == ["keep_cut mode=apply", NOTHING]


@pytest.mark.parametrize("status", [429, 500, 503])
def test_k09_an_answer_from_another_address_keeps_nothing(go, status):
    """The third page sends to a page of the same shop, and that one is refused."""

    def world():
        moved = {"location": rty._origin("S1") + "/password"}
        merchants, routes = _shops(("S1", {3: (302, moved, "")}))()
        routes[moved["location"]] = (status, {}, "")
        return merchants, routes

    before, run = go(world), go(world, "apply")
    assert run.urls_of("S1")[-1].endswith("/password")
    assert _writes(run) == _writes(before) and _lines(run)[1:] == [NOTHING]


@pytest.mark.parametrize(
    "last",
    [
        *((n, CHECK, "<html>wait</html>") for n in (429, 503, 520)),
        (429, HTML, "<html><title>Just a moment...</title></html>"),
        (503, HTML, "<html><h1>Please verify you are human</h1></html>"),
        (429, HTML, "<p>Your connection needs to be verified</p>"),
        (429, HTML, '<form><div class="H-Captcha"></div></form>'),
        (500, HTML, '<div class="cf-turnstile"></div>'),
        (429, {"content-type": "application/json"}, '{"challenge": "x"}'),
        (429, {}, "Please verify you are a person"),
        (503, {}, "Verify that you are not a machine"),
        (429, {}, "Are you a robot?"),
        (429, {}, "Prove that you are HUMAN"),
        (429, HTML, "<title>Verifying your connection...</title>"),
        (503, {}, "Please wait while your request is being verified"),
        (503, {}, "Checking your browser before you go on"),
    ],
)
def test_k10_a_page_that_asks_for_a_proof_keeps_nothing(go, last):
    _kept_nothing(go, last, "check")


@pytest.mark.parametrize(
    "last",
    [
        (429, {}, "You have been Blocked."),
        (503, {}, "Access denied"),
        (429, {}, "forbidden"),
        (500, {}, '{"message": "Automated access is not allowed"}'),
    ],
)
def test_k10b_a_page_that_says_no_keeps_nothing(go, last):
    _kept_nothing(go, last, "denied")


def _kept_nothing(go, last, end):
    world, store = _shops(("S1", {3: last}), ("S2", {})), Store()
    before, run = go(world), go(world, "apply", store=store)
    assert rty._snap(run, records=False) == rty._snap(before, records=False)
    assert _others(run) == before.msgs and store.asked == []
    held = _held("S1", end, standing=-1, gain=0, asks=0)
    assert _lines(run)[1:] == [held, _total(1, 0, 0)]


@pytest.mark.parametrize("word", ["dns", "refused"])
def test_k11_an_address_check_that_says_no_keeps_nothing(go, monkeypatch, word):
    async def validate(rig, url):
        rig.validates.append(url)
        return word if url.endswith("page=3") else "ok"

    monkeypatch.setattr(rty._d09().Rig, "validate", validate)
    before, run = go(CUT), go(CUT, "apply")
    assert len(run.urls_of("S1")) == 3  # two pages and the currency's probe
    assert _writes(run) == _writes(before) and _lines(run)[1:] == [NOTHING]


def test_k11b_a_page_that_the_robots_file_closes_keeps_nothing(go):
    def world():
        d09, origin = rty._d09(), rty._origin("S1")
        merchants, routes = _shops(("S1", {}))()
        robots = d09._robots(origin, "User-agent: *\nDisallow: /*page=3\n")
        return [d09._merchant(rty._h("S1"), robots=robots)], routes

    before, run = go(world), go(world, "apply")
    assert run.reason("S1", "k11b") == "robots" and run.report["hosts"][0]["pages"] == 2
    assert _writes(run) == _writes(before) and _lines(run)[1:] == [NOTHING]


def test_k12_a_wrong_currency_keeps_nothing(go):
    probe = json.dumps({"product": {"variants": [{"price_currency": "AED"}]}})

    def world():
        merchants, routes = _shops(("S1", {}))()
        routes[rty._origin("S1") + "/products/"] = (200, {}, probe)
        return merchants, routes

    before, run = go(world), go(world, "apply")
    assert run.reason("S1", "k12") == "currency_disagrees"
    assert _writes(run) == _writes(before) and _lines(run)[1:] == [NOTHING]


def test_k13_a_fault_of_our_own_keeps_nothing(go, monkeypatch):
    fw = rty._d09()._mods()[1]
    plain, seen = fw.map_shopify, []

    def fourth_breaks(*args):
        seen.append(1)
        if len(seen) % 4 == 0:
            raise ValueError("invented")
        return plain(*args)

    monkeypatch.setattr(fw, "map_shopify", fourth_breaks)
    run = go(_shops(("S1", {})), "apply")
    assert run.reason("S1", "k13") == "error_ValueError"
    assert _written(run) == 0 and _lines(run)[1:] == [NOTHING]


@pytest.mark.parametrize("name, flag, row", rty.READERS)
def test_k14_the_two_page_readers_are_as_before(go, name, flag, row):
    mod = rty._reader_mod(name)
    refused = {mod.EXPECTED_URLS[-1]: [rty._no(None)] * 3}
    more = {"extra": ((flag, "apply"),)}
    before = go(rty._reader_world(mod, row, refused), **more)
    run = go(rty._reader_world(mod, row, refused), "apply", **more)
    assert run.report["hosts"][0]["reason"] == "throttled"
    assert rty._snap(run, records=False) == rty._snap(before, records=False)
    assert _others(run) == before.msgs and _lines(run)[1:] == [NOTHING]


# ------------------------------------------------------------------------- the switch
def test_k15_dry_only_says_it(go):
    world = _shops(("S1", {3: rty._no(None)}), ("W2", {3: rty._fail}), ("S3", {}))
    before, run = go(world), go(world, "true")
    assert rty._snap(run, records=False) == rty._snap(before, records=False)
    assert _others(run) == before.msgs
    held = [_held("S1"), _held("W2", "silent"), _total(2, 2, 8)]
    assert _lines(run) == ["keep_cut mode=dry"] + held


@pytest.mark.parametrize("word", ["", " ", "false", "0", "off", "dry", "applied", "x"])
def test_k16_off_is_as_before(go, word):
    world, store = _shops(("S1", {3: rty._no(None)}), ("S2", {})), Store()
    assert rty._snap(go(world, word, store=store)) == rty._snap(go(world))
    assert store.asked == []


def test_k17_off_runs_nothing_of_it(go, monkeypatch):
    fw, asked = rty._d09()._mods()[1], []
    plain = fw._cut_short
    monkeypatch.setattr(fw, "_cut_short", lambda *a: asked.append(1) or plain(*a))
    go(CUT)
    assert asked == []
    go(CUT, "apply")
    assert asked == [1]


def test_k18_the_readers_own_dry_mode_writes_nothing(go):
    before, run = go(CUT, main="true"), go(CUT, "apply", main="true")
    assert _writes(run) == _writes(before)
    assert _lines(run)[1:] == [_held("S1"), _total(1, 1, 4)]


def test_k19_the_switch_is_read_once_a_run(go, monkeypatch):
    def late(word):
        def answer(url):
            monkeypatch.setenv(KEEP, word)
            return rty._no(None)

        return answer

    run = go(_shops(("S1", {3: late("false")}), ("S2", {3: rty._no(None)})), "apply")
    assert _lines(run)[1:] == [_held("S1"), _held("S2"), _total(2, 2, 8)]
    assert _written(run) == 8
    run = go(_shops(("S1", {3: late("apply")}), ("S2", {3: rty._no(None)})))
    assert _lines(run) == [] and _written(run) == 0


# ------------------------------------------------------------ beside the other switches
def test_k20_strict_and_the_stop_after_three(go):
    """A shop whose first page was read counts for the stop as before: not at all."""
    more = {"strict": "true", "stop": "apply"}
    labels = ["S1", "S2", "S3", "S4"]
    world = _shops(*[(label, {3: rty._no(60)}) for label in labels])
    before, run = go(world, **more), go(world, "apply", **more)
    assert [run.reason(label, "k20") for label in labels] == ["throttled"] * 4
    assert run.rig.fetches == before.rig.fetches
    assert run.rig.sleeps == before.rig.sleeps
    assert _others(run, totals=False) == _others(before, totals=False)
    assert _lines(run)[1:] == [_held(x) for x in labels] + [_total(4, 4, 16)]
    whole = go(_shops(*[(label, {}) for label in labels]), **more)
    assert _writes(run) == _writes(whole)


def test_k21_the_second_ask_comes_first(go):
    end = rty._d09()._shop_page([])
    answered = _shops(("S1", {3: rty._then([rty._no(60)], end)}))
    run = go(answered, "apply", retry="apply")
    assert run.reason("S1", "k21") == "ok" and _lines(run)[1:] == [NOTHING]
    twice = _shops(("S1", {3: rty._then([rty._no(60)] * 2, end)}))
    run = go(twice, "apply", retry="apply")
    assert run.reason("S1", "k21") == "throttled" and rty._named(run) == [60]
    assert _lines(run)[1:] == [_held("S1"), _total(1, 1, 4)]


# ------------------------------------------------------------------------ the log lines
def test_k22_where_the_lines_stand(go):
    run = go(_shops(("S1", {}), ("S2", {3: rty._no(None)})), "apply", retry="true")
    where = [
        i for i, m in enumerate(run.msgs) if m.startswith(run.prefix + " keep_cut")
    ]
    assert len(where) == 3 and where[0] < run.host_line("S1", "k22")
    assert where[1] == run.host_line("S2", "k22") - 1
    assert where[2] == len(run.msgs) - 2
    assert run.msgs[-1].startswith(run.prefix + " retry_total ")


def test_k23_the_lines_hold_words_and_numbers_only():
    formats = []
    for node, call in rty._hra()._logger_calls():
        if " keep_cut" not in node.value:
            continue
        formats.append(node.value)
        assert "%" not in node.value.replace("%s", "").replace("%d", "")
        assert not call.keywords
        for part in ast.walk(call):
            assert not isinstance(part, (ast.JoinedStr, ast.BinOp))
            if isinstance(part, ast.Attribute):
                assert part.attr not in ("headers", "body", "url", "status")
    assert len(formats) == 4
