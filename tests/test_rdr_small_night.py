"""RDR-SMALL in a night of the reader: each row rule unset, dry (it counts) and apply (it
changes rows). Every shop, product and code is invented; no row opens a connection."""

import logging
from datetime import datetime, timedelta, timezone

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_rdr_keep_cut as kept
from tests import test_rdr_perf_perfume_test as perf
from tests import test_rdr_retry as rty
from tests import test_s81_d09_feed_walker as d09
from tests import test_s81_s19_gap_queue as gap

FLAGS = {
    "market": "ENABLE_FEED_WALKER_MARKET_ISO",
    "second_page": "ENABLE_FEED_WALKER_SECOND_PAGE",
    "codes": "ENABLE_FEED_WALKER_SKU_GTIN",
    "size": "ENABLE_FEED_WALKER_SIZE_RULE",
}
UNIT = "[FEED_WALKER] row_rules "
SHOP, WOO = perf.SHOP_A, perf.WOO_A
AMBER = "Quenvara Amber Eau de Parfum 100ml"
#: a set: today's reading takes the size of one of its bottles
SET = "Quenvara Cedar Eau de Parfum Set 3 x 10ml"
#: the kept cut's bench: a full page has two products, and the store can be asked
go = kept.go


def _shopify(products, country="BH"):
    row = d09._merchant(SHOP, rank=1, country=country)
    origin = "https://" + SHOP
    return [row], {
        origin + "/meta.json": hra._meta(country=country),
        origin + "/products.json": d09._shop_page(products),
    }


def _woo(names, country="BH", skus=None):
    products = [
        dict(perf._woo(d09, i, name), sku=skus[i] if skus else "W-%d" % i)
        for i, name in enumerate(names)
    ]
    merchants, routes = perf._woo_host(d09, WOO, products, 2)
    return [dict(merchants[0], country=country)], routes


def _in(country, part):
    """The same shops with this country in their rows."""
    merchants, routes = part
    return [dict(row, country=country) for row in merchants], routes


def _night(monkeypatch, tmp_path, caplog, world, more=(), main="apply", **modes):
    """One night (main apply: it writes): the strict Shopify mode is on, each rule named has this mode."""
    extra = [(perf.STRICT_FLAG, "true"), *more]
    extra += [(FLAGS[rule], mode) for rule, mode in modes.items()]
    return perf._walk(monkeypatch, tmp_path, caplog, world, main=main, extra=extra)


def _offers(run):
    """(shop, size, market, price) of every offer row, sorted."""
    rows = [
        (o["merchant_id"], o["size_ml"], o["market"], float(o["amount"]))
        for o in run.rows()[2]
    ]
    return sorted(rows, key=str)


def _lines(run):
    """The unit's log lines, without the names all of them share."""
    return [text[len(UNIT) :] for _, _, text in run.records if text.startswith(UNIT)]


def _counts(run, host):
    """The counts above 0 of a shop's line; {} when it has none."""
    found = [text for text in _lines(run) if text.startswith("host=%s " % host)]
    assert len(found) < 2
    pairs = [part.split("=") for text in found for part in text.split()[2:]]
    return {name: int(count) for name, count in pairs if int(count)}


# ------------------------------------------------------------------ the four rules
@pytest.mark.parametrize(
    "mode, uae, ksa, counts",
    [(None, "UAE", "KSA", {}), ("true", "UAE", "KSA", {"market": 1})]
    + [("apply", "AE", "SA", {"market": 1})],
)
def test_n1_the_market_code(monkeypatch, tmp_path, caplog, mode, uae, ksa, counts):
    world = perf._join(
        _woo([AMBER], country="UAE"),
        _in("KSA", perf._salla_host(d09, [perf.A0], 3)),
        _in("KSA", perf._zid_host(d09, [perf.Z0], 4)),
        _shopify([perf._shop(d09, 1, AMBER)]),
    )
    run = _night(monkeypatch, tmp_path, caplog, world, market=mode)
    assert {(shop, market) for shop, _, market, _ in _offers(run)} == {
        (WOO, uae),
        (perf.SALLA_A, ksa),
        (perf.ZID_A, ksa),
        (SHOP, "BH"),
    }
    assert _counts(run, WOO) == _counts(run, perf.SALLA_A) == counts
    assert _counts(run, perf.ZID_A) == counts and _counts(run, SHOP) == {}


@pytest.mark.parametrize("strict", ["true", None])
@pytest.mark.parametrize(
    "mode, prices, counts",
    [(None, [20.0, 30.0, 45.0], {}), ("true", [20.0, 30.0, 45.0], {"second_page": 2})]
    + [("apply", [45.0], {"second_page": 2})],
)
def test_n2_the_second_page(
    monkeypatch, tmp_path, caplog, mode, prices, counts, strict
):
    """The third page is a second page too, and the only one of its product."""
    pages = [perf._shop(d09, n, AMBER) for n in (1, 2)]
    pages.append(perf._shop(d09, 3, "Quenvara Dune Eau de Parfum 100ml"))
    pages[1]["handle"] = pages[0]["handle"] + "-employee"
    pages[2]["handle"] = "quenvara-dune-employees-2"
    pages[1]["variants"][0]["price"], pages[2]["variants"][0]["price"] = (
        "20.000",
        "30.000",
    )
    more = [(perf.STRICT_FLAG, strict)]
    run = _night(monkeypatch, tmp_path, caplog, _shopify(pages), more, second_page=mode)
    assert sorted(price for *_, price in _offers(run)) == prices
    assert len(run.rows()[0]) == (1 if mode == "apply" else 2)
    assert _counts(run, SHOP) == counts


@pytest.mark.parametrize("mode, copies", [(None, 1), ("true", 1), ("apply", 0)])
def test_n2c_a_second_page_is_not_counted_as_a_copy(
    monkeypatch, tmp_path, caplog, mode, copies
):
    """This rule stands before the copy mark, which never sees a page that is left out here."""
    page = dict(perf._shop(d09, 1, AMBER + " Clone"), handle="quenvara-amber-employee")
    more = [("ENABLE_FEED_WALKER_COPY_MARK", "apply")]
    run = _night(
        monkeypatch, tmp_path, caplog, _shopify([page]), more, second_page=mode
    )
    said = [text for _, _, text in run.records]
    (line,) = [text for text in said if text.startswith("[FEED_WALKER] copy host=")]
    assert " copy=%d " % copies in line and _offers(run) == []


def test_n2b_only_shopify_has_second_pages(monkeypatch, tmp_path, caplog):
    merchants, routes = _woo([AMBER])
    page = dict(perf._woo(d09, 1, AMBER), slug="amber-employee")
    page["permalink"] = "https://%s/product/amber-employee/" % WOO
    routes = {url: d09._woo_page([page]) for url in routes}
    run = _night(
        monkeypatch, tmp_path, caplog, (merchants, routes), second_page="apply"
    )
    assert len(_offers(run)) == 1 and _counts(run, WOO) == {}


@pytest.mark.parametrize(
    "mode, names, given",
    [(None, 20, 0), ("true", 20, 0), ("apply", 20, 20), ("apply", 19, 0)]
    + [("apply", 100, 0)],  # a full page, and the walk may read only one
)
def test_n3_the_barcodes(monkeypatch, tmp_path, caplog, mode, names, given):
    words = [
        "%s%s" % (chr(97 + n % 26) * 3, chr(97 + n // 26) * 3) for n in range(names)
    ]
    codes = [d09._gtin("62990000%04d" % n) for n in range(names)]
    world = _woo(
        ["Quenvara %s Eau de Parfum 100ml" % word for word in words], skus=codes
    )
    more = [(perf.PAGES_KNOB, "1")]
    run = _night(monkeypatch, tmp_path, caplog, world, more=more, codes=mode)
    variants = run.rows()[1]
    assert sorted(v["sku"] for v in variants) == sorted(codes)
    found = [v for v in variants if v["gtin"] is not None]
    assert len(found) == given and all(v["gtin"] == v["sku"] for v in found)
    assert {p["identity_confidence"] for p in run.rows()[0]} == {"medium"}
    counts = {"sku_numbers": names, "sku_valid": names}
    if names > 19:
        counts["codes_found"] = names
    assert _counts(run, WOO) == ({} if mode is None or names == 100 else counts)


def _codes(n):
    return [d09._gtin("62990000%04d" % k) for k in range(n)]


def test_n3b_the_barcodes_of_a_shopify_shop(monkeypatch, tmp_path, caplog):
    pages = [
        perf._shop(d09, n, "Quenvara %s Eau de Parfum 100ml" % (chr(97 + n) * 4))
        for n in range(20)
    ]
    for page, code in zip(pages, _codes(20), strict=True):
        page["variants"][0]["sku"] = code
    run = _night(monkeypatch, tmp_path, caplog, _shopify(pages), codes="apply")
    assert [v["gtin"] for v in run.rows()[1]] == _codes(20)


def test_n3c_the_sizes_that_get_no_code(monkeypatch, tmp_path, caplog):
    """Beside 20 sizes with a code: one with two, a set, and a row that the store cannot hold."""
    names = ["Quenvara %s Eau de Parfum 100ml" % (chr(97 + n) * 4) for n in range(21)]
    names += [names[20], SET, AMBER]
    skus = _codes(23) + ["A\x00B"]
    run = _night(monkeypatch, tmp_path, caplog, _woo(names, skus=skus), codes="apply")
    assert sorted(v["gtin"] for v in run.rows()[1] if v["gtin"]) == sorted(_codes(20))
    counts = dict(sku_numbers=23, sku_valid=23, codes_found=20)
    assert _counts(run, WOO) == dict(counts, codes_two_skus=1, codes_of_sets=1)


def test_n3d_when_the_codes_are_filled(monkeypatch, tmp_path, caplog):
    """Before a shop's rows are sent, and only where the whole shop is read in one night."""
    from scripts import cron_feed_walker as fw
    from scripts import feed_row_rules as rules

    seen, write, fill = [], fw._write_host, rules.RowRules.fill_codes
    monkeypatch.setattr(
        fw, "_write_host", lambda *a: (seen.append("write"), write(*a))[1]
    )
    monkeypatch.setattr(
        rules.RowRules, "fill_codes", lambda *a: (seen.append("fill"), fill(*a))[1]
    )
    world = perf._join(
        _shopify([perf._shop(d09, 1, AMBER)]),
        _woo([AMBER]),
        perf._salla_host(d09, [AMBER], 3),
        perf._zid_host(d09, [AMBER], 4),
    )
    _night(monkeypatch, tmp_path, caplog, world, codes="apply")
    assert seen == ["fill", "write", "fill", "write", "write", "write"]


@pytest.mark.parametrize(
    "mode, small, counts",
    [(None, 10, {}), ("true", 10, {"size_same": 1, "size_none": 1})]
    + [("apply", None, {"size_same": 1, "size_none": 1})],
)
def test_n4_the_size(monkeypatch, tmp_path, caplog, mode, small, counts):
    world = perf._join(
        _shopify([perf._shop(d09, 1, AMBER), perf._shop(d09, 2, SET)]),
        _woo([AMBER, SET]),
        perf._salla_host(d09, [AMBER, SET], 3),
        perf._zid_host(d09, [AMBER, SET], 4),
    )
    run = _night(monkeypatch, tmp_path, caplog, world, size=mode)
    for shop in (SHOP, WOO, perf.SALLA_A, perf.ZID_A):
        assert {size for host, size, *_ in _offers(run) if host == shop} == {100, small}
        assert _counts(run, shop) == counts, shop
    sizes = {v["id"]: v["size_ml"] for v in run.rows()[1]}
    assert all(sizes[o["variant_id"]] == o["size_ml"] for o in run.rows()[2])


def test_n4b_the_old_shopify_mode_reads_sizes_as_today(monkeypatch, tmp_path, caplog):
    more = [(perf.STRICT_FLAG, None)]
    world = _shopify([perf._shop(d09, 1, SET)])
    run = _night(monkeypatch, tmp_path, caplog, world, more, size="apply")
    assert [size for _, size, *_ in _offers(run)] == [10] and _counts(run, SHOP) == {}


def test_n5_the_options_of_one_page(monkeypatch, tmp_path, caplog):
    options = [perf._variant(1, "50ml"), perf._variant(2, "100 ml / Box")]
    page = perf._shop(d09, 1, "Quenvara Amber Eau de Parfum", variants=options)
    for mode in (None, "apply"):
        run = _night(monkeypatch, tmp_path, caplog, _shopify([page]), size=mode)
        assert {size for _, size, *_ in _offers(run)} == {50, 100}, mode


def test_n5b_the_options_of_a_set_have_no_price(monkeypatch, tmp_path, caplog):
    """Without a size nothing tells the options apart: the strict mode refuses them."""
    options = [perf._variant(1, "50ml"), perf._variant(2, "100ml")]
    page = perf._shop(d09, 1, "Quenvara Amber Eau de Parfum Gift Set", variants=options)
    run = _night(monkeypatch, tmp_path, caplog, _shopify([page]), size="apply")
    assert _offers(run) == [] and _counts(run, SHOP) == {
        "size_none": 2,
        "options_lost": 2,
    }


# ------------------------------------------------------------------ the switches
def _full_world():
    """A second page and a set at one shop; 20 barcodes as SKUs at a shop of the Emirates."""
    second = dict(perf._shop(d09, 3, AMBER), handle="quenvara-amber-employee")
    pages = [perf._shop(d09, 1, AMBER), perf._shop(d09, 2, SET), second]
    codes = [d09._gtin("62990000%04d" % n) for n in range(20)]
    names = ["Quenvara %s Eau de Parfum 50ml" % (chr(97 + n) * 4) for n in range(20)]
    return perf._join(_shopify(pages), _woo(names, country="UAE", skus=codes))


def test_n6_off_is_today(monkeypatch, tmp_path, caplog):
    unset = _night(monkeypatch, tmp_path, caplog, _full_world())
    assert len(unset.rows()[2]) == 23 and _lines(unset) == []
    for word in ("", "false", "0", "off", "dry", "maybe"):
        modes = dict.fromkeys(FLAGS, word)
        run = _night(monkeypatch, tmp_path, caplog, _full_world(), **modes)
        same = perf._same_rig(run, unset)
        assert same == [(field, True) for field, _ in same], word
        assert run.records == unset.records, word


def test_n5c_the_perfume_test_reads_sizes_as_today():
    """Whether a page is a perfume does not depend on the size rule."""
    from scripts import cron_feed_walker as fw

    assert fw._perf_rule_size("Quenvara Amber 50ml + 100ml", None) == (50, False)


def test_n6b_dry_changes_nothing_but_its_own_lines(monkeypatch, tmp_path, caplog):
    unset = _night(monkeypatch, tmp_path, caplog, _full_world())
    for word in ("true", " YES "):
        modes = dict.fromkeys(FLAGS, word)
        run = _night(monkeypatch, tmp_path, caplog, _full_world(), **modes)
        same = perf._same_rig(run, unset)
        assert same == [(field, True) for field, _ in same], word
        assert run.report == unset.report and len(_lines(run)) == 4
        assert [r for r in run.records if UNIT not in r[2]] == unset.records, word


def test_n6c_the_word_apply_in_any_case(monkeypatch, tmp_path, caplog):
    run = _night(
        monkeypatch, tmp_path, caplog, _full_world(), market=" Apply ", size="APPLY"
    )
    line = "market=apply second_page=off codes=off size=apply option=off"
    assert _lines(run)[0] == line


def test_n6d_a_night_that_does_not_write_counts_too(monkeypatch, tmp_path, caplog):
    modes = dict.fromkeys(FLAGS, "true")
    wrote = _night(monkeypatch, tmp_path, caplog, _full_world(), **modes)
    run = _night(monkeypatch, tmp_path, caplog, _full_world(), main="true", **modes)
    assert run.rows() == [[], [], []] and _lines(run) == _lines(wrote)


def test_n10_all_four_together(monkeypatch, tmp_path, caplog):
    modes = dict.fromkeys(FLAGS, "apply")
    run = _night(monkeypatch, tmp_path, caplog, _full_world(), **modes)
    assert _offers(run) == sorted(
        [(SHOP, 100, "BH", 45.0), (SHOP, None, "BH", 45.0)]
        + [(WOO, 50, "AE", 12.5)] * 20,
        key=str,
    )
    given = {v["id"] for v in run.rows()[1] if v["gtin"] is not None}
    assert given == {o["variant_id"] for o in run.rows()[2] if o["merchant_id"] == WOO}
    assert _counts(run, SHOP) == {"second_page": 1, "size_same": 1, "size_none": 1}
    numbers = dict.fromkeys(("market", "sku_numbers", "sku_valid", "codes_found"), 20)
    assert _counts(run, WOO) == dict(numbers, size_same=20)


def test_n7_the_lines(monkeypatch, tmp_path, caplog):
    world = perf._join(
        _shopify([perf._shop(d09, 1, SET)]), _woo([AMBER], country="UAE")
    )
    modes = dict(market="apply", second_page="true", codes="off", size="1")
    run = _night(monkeypatch, tmp_path, caplog, world, **modes)
    zeros = (
        "sku_numbers=0 sku_valid=0 codes_found=0 codes_two_skus=0 codes_two_sizes=0 "
    )
    zeros += "codes_refused_range=0 codes_of_sets=0 "
    ends = (
        "options_lost=0 option_tester=0 option_sample=0 option_refill=0 option_set=0 "
    )
    ends += "option_sizes=0 option_care=0 option_flawed=0 option_last=0 option_extra=0 "
    ends += "option_alone=0 option_back=0 option_blocked=0 option_unknown=0 "
    ends += "option_page=0 error=0"
    assert _lines(run) == [
        "market=apply second_page=dry codes=off size=dry option=off",
        "host=%s reason=ok market=0 second_page=0 %ssize_same=0 size_none=1 size_other=0 %s"
        % (SHOP, zeros, ends),
        "host=%s reason=ok market=1 second_page=0 %ssize_same=1 size_none=0 size_other=0 %s"
        % (WOO, zeros, ends),
        "total market=1 second_page=0 %ssize_same=1 size_none=1 size_other=0 %s"
        % (zeros, ends),
    ]
    quiet = _night(
        monkeypatch,
        tmp_path,
        caplog,
        _shopify([perf._shop(d09, 1, AMBER)]),
        market="true",
    )
    assert [text.split(" ")[0] for text in _lines(quiet)] == ["market=dry", "total"]


def test_n7b_a_shop_that_ends_with_an_error(monkeypatch, tmp_path, caplog):
    """Its rows are not written: its own line says so, and the totals leave it out."""
    from scripts import feed_row_rules as rules

    def broken(*_given):
        raise RuntimeError("invented")

    monkeypatch.setattr(rules.RowRules, "fill_codes", broken)
    world = _woo([AMBER], country="UAE")
    run = _night(monkeypatch, tmp_path, caplog, world, market="apply")
    _, host, total = _lines(run)
    assert host.startswith("host=%s reason=error_RuntimeError market=1 " % WOO)
    assert total.startswith("total market=0 ") and run.rows() == [[], [], []]


@pytest.mark.parametrize("keep", ["apply", "true", None])
def test_n7c_a_cut_shop_that_is_kept_counts(go, keep):
    """The totals count the rows that are written: those of a kept cut too, else none."""
    world = kept._shops(("W1", {3: rty._no(None)}))
    run = go(world, keep=keep, extra=((FLAGS["size"], "true"),))
    _, host, total = [m for m in run.msgs if m.startswith(UNIT)]
    assert host.startswith("%shost=%s reason=throttled " % (UNIT, rty._h("W1")))
    sizes, sums = (m.split(" size_same=")[1].split()[0] for m in (host, total))
    assert int(sizes) > 0 and sums == (sizes if keep == "apply" else "0")
    assert bool(kept._written(run)) is (keep == "apply")


@pytest.mark.parametrize("step", ["refresh", "search"])
@pytest.mark.parametrize(
    "rule, mode, market",
    [("market", None, "UAE"), ("market", "true", "UAE"), ("market", "apply", "AE")]
    + [("size", "apply", "UAE")],
)
def test_n8_the_enrichment_job(monkeypatch, rule, mode, market, step):
    """The job that fills gaps writes the market as the reader does."""
    from app.services import price_service
    from scripts import cron_kb_enrich as job

    hra._clean_env(monkeypatch)
    d09._set(monkeypatch, FLAGS[rule], mode)
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    host = "shop-n8.example.test"
    price = {"amount": 45.0, "currency": "AED", "source_method": "page_scrape"}
    monkeypatch.setattr(price_service, "extract_price_from_html", lambda *a, **k: price)
    run = job.EnrichRun(client=None, redis=None, now=now, web=False)
    sent = []
    run.writer = type(
        "W",
        (),
        {"variants": lambda self, rows: None, "offers": lambda self, r: sent.extend(r)},
    )()
    url = "https://%s/products/amber" % host
    answer = type("R", (), {"url": url, "body": "", "status": 200})()
    row = {"host": host, "country": " uae ", "currency_hint": "AED", "registry": []}
    pid, product = "fragrances|quenvara|amber|EDP", {
        "brand": "Quenvara",
        "name": "Amber",
    }
    offer = {"variant_id": pid + "|100", "size_ml": 100} if step == "refresh" else None
    run.harvest(step, pid, product, row, answer, url, offer)
    assert [offer["market"] for offer in sent] == [market]


@pytest.mark.parametrize(
    "rule, mode, left_out",
    [("market", "apply", True), ("size", "apply", True), ("market", "true", False)]
    + [("size", "true", False), ("second_page", "apply", False)],
)
def test_n8b_a_refresh_leaves_replaced_rows(monkeypatch, caplog, rule, mode, left_out):
    """One page has the row of the night before the rules and the newer one; another page has one old row."""
    monkeypatch.setattr(gap._common(), "_now", lambda: gap.NOW)
    pid = gap._pid("A")

    def stored(url, days, size, market):
        stamp = (gap.NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        row = dict(variant_id=gap._vid(pid, size), size_ml=size, market=market)
        row.update(merchant_id=gap.HOST_A, canonical_url=url, observed_currency="BHD")
        row.update(
            amount="42.500", list_vs_sale="unknown", evidence_rung="page_evidence"
        )
        return dict(
            row, in_stock=True, last_seen=stamp, captured_at=stamp, first_seen=stamp
        )

    old, new = stored(gap.PDP_A, 2, 10, "UAE"), stored(gap.PDP_A, 1, None, "AE")
    tables = {
        "kb_gaps": [gap._gap(pid, "price", demand=5)],
        "kb_products": gap._products("A"),
        "kb_merchants": [gap._merchant(gap.HOST_A)],
        "kb_offers": [old, new, stored(gap.PDP_A2, 9, 50, "UAE")],
        "kb_variants": [],
    }
    pages = (gap.PDP_A, gap.PDP_A2)
    res = gap._run(
        monkeypatch,
        caplog,
        "apply",
        tables=tables,
        plan={url: ("status", 200, "<html/>") for url in pages},
        extract={url: dict(gap.EXTRACTED, url=url) for url in pages},
        argv=["--leg", "refresh"],
        fill=False,
        env={FLAGS[rule]: mode},
    )
    asked = [got["url"] for got in res["fetch"].gets]
    assert asked == ([] if left_out else [gap.PDP_A]) + [gap.PDP_A, gap.PDP_A2]


def test_n9_no_product_text_in_a_line(monkeypatch, tmp_path, caplog):
    world = perf._join(
        _shopify([perf._shop(d09, 1, SET)]), _woo([AMBER], country="UAE")
    )
    run = _night(monkeypatch, tmp_path, caplog, world, **dict.fromkeys(FLAGS, "apply"))
    assert len(_lines(run)) == 4
    assert not [text for text in _lines(run) if "quenvara" in text.casefold()]
    assert all(level == logging.INFO for _, level, text in run.records if UNIT in text)
