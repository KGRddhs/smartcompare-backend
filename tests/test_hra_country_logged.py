"""HR-a country rule (frozen failing rows): with ENABLE_FEED_WALKER_SHOPIFY_STRICT on, the shop's declared
CURRENCY decides and a declared COUNTRY other than the row's is logged and counted, never a stop.

  * c1: meta currency BHD and country AE on a BH row: the host is read (meta, then the pages), its offers
    keep the row's market, and the mismatch is counted ``country_disagrees``.
  * c2: a currency other than the row's still ends the host ``currency_disagrees`` after one request, with
    nothing written, whatever the country.
  * c3: the mismatch is named in the per-host strict line (``meta=country_disagrees``) and counted in the
    report; the line carries the host, constant words and integers only.
Switch off: the reader as today (pinned by P1 of test_hra_reader_shop_rows.py). Hermetic: the D09 rig and
the helpers of test_hra_reader_shop_rows.py, synthetic ``*.example.com`` hosts and meta bodies, no socket.
Before the rule is built the rows that need it fail on an AssertionError only.
"""
import logging
import re

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_s81_d09_feed_walker as d09


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    hra._clean_env(monkeypatch)
    yield


def _page1(origin):
    return origin + "/products.json?limit=250&page=1"


def test_hra_c1_country_mismatch_counted_host_read(monkeypatch, tmp_path):
    o = "https://" + hra.SHOP_A
    rig, rep = hra._walk(monkeypatch, tmp_path, [d09._merchant(hra.SHOP_A)],
                         hra._one_shop(meta=hra._meta("BHD", "AE")))
    h = hra._host(rep, hra.SHOP_A)
    assert h["reason"] == "ok", "a country other than the row's stopped the host"
    assert rig.urls() == [o + "/meta.json", _page1(o)]
    offers = rig.client.rows("kb_offers")
    assert offers, "the host was read but nothing was written"
    assert {(x["market"], x["observed_currency"]) for x in offers} == {("BH", "BHD")}
    assert h["counts"].get("country_disagrees") == 1


C2_CASES = (("AED", "BH"), ("AED", "AE"), ("QAR", "BH"))


def test_hra_c2_currency_still_decides(monkeypatch, tmp_path):
    o = "https://" + hra.SHOP_A
    for n, (currency, country) in enumerate(C2_CASES):
        case = "%s / %s" % (currency, country)
        rig, rep = hra._walk(monkeypatch, tmp_path, [d09._merchant(hra.SHOP_A)],
                             hra._one_shop(meta=hra._meta(currency, country)), name="c2_%d.json" % n)
        assert hra._host(rep, hra.SHOP_A)["reason"] == "currency_disagrees", case
        assert rig.urls() == [o + "/meta.json"], case
        assert hra._kb_writes(rig) == [], case


def test_hra_c3_mismatch_in_strict_line_and_counts(monkeypatch, tmp_path, caplog):
    common, fw = d09._mods()
    prefix = d09._attr(fw, "PREFIX")
    a, b = "https://" + hra.SHOP_A, "https://" + hra.SHOP_B
    merchants = [d09._merchant(hra.SHOP_A, rank=1), d09._merchant(hra.SHOP_B, rank=2)]
    routes = {a + "/meta.json": hra._meta("BHD", "AE"), a + "/products.json": d09._shop_page([d09._shop_product(0)]),
              b + "/meta.json": hra._meta("BHD", "BH"), b + "/products.json": d09._shop_page([d09._shop_product(1)])}
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = hra._walk(monkeypatch, tmp_path, merchants, routes, mode="true", name="c3.json")
    lines = {}
    for r in caplog.records[start:]:
        if r.name not in hra.G2_LOGGERS or "size_collision" not in r.getMessage():
            continue
        for host in (hra.SHOP_A, hra.SHOP_B):
            if re.search(r"\bhost=%s(\s|$)" % re.escape(host), r.getMessage()):
                lines.setdefault(host, []).append(r)
    assert sorted(lines) == sorted([hra.SHOP_A, hra.SHOP_B]), "one strict line per Shopify host"
    assert all(len(v) == 1 for v in lines.values()), "one strict line per Shopify host"
    line_a, line_b = lines[hra.SHOP_A][0], lines[hra.SHOP_B][0]
    assert "meta=country_disagrees" in line_a.getMessage(), "the mismatch is not named in the strict line"
    assert "meta=ok" in line_b.getMessage()
    for r in (line_a, line_b):
        assert r.levelno == logging.INFO and isinstance(r.args, tuple) and r.args
        for arg in r.args:
            word_like = isinstance(arg, str) and re.fullmatch(r"[a-z][a-z_]{0,31}", arg) is not None
            ok = (isinstance(arg, int) and not isinstance(arg, bool)) or word_like or arg in (
                prefix, hra.SHOP_A, hra.SHOP_B)
            assert ok, "the strict line carries a value that is not the host, a constant word or an int"
    ha, hb = hra._host(rep, hra.SHOP_A), hra._host(rep, hra.SHOP_B)
    assert ha["reason"] == "ok" and ha["counts"].get("country_disagrees") == 1
    assert hb["reason"] == "ok" and "country_disagrees" not in hb["counts"]
