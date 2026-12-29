"""RDR-FIRST: the reader can ask some shops before all others.

Setting FEED_WALKER_FIRST_HOSTS, hosts with commas between them; unset, the order is as
before. The bench is that of tests/test_rdr_retry.py. Every shop is invented.
"""

from urllib.parse import urlsplit

import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)
import pytest

from tests import test_rdr_retry as rty

FIRST = "FEED_WALKER_FIRST_HOSTS"
SHOPS = ["S1", "W1", "S2", "S3", "S4"]
NO = [rty._no(60)]


@pytest.fixture
def go(monkeypatch, tmp_path, caplog):
    def run(named=None, spec=None, **more):
        world = spec or [(label, []) for label in SHOPS]
        extra = ((FIRST, named),)
        return rty._go(monkeypatch, tmp_path, caplog, world, None, extra=extra, **more)

    return run


def _hosts(*labels):
    return [rty._h(label) for label in labels]


def _asked(run):
    """The shops in the order of their first request."""
    return list(dict.fromkeys(urlsplit(url).hostname for url in run.rig.urls()))


def _line(run):
    return [m for m in run.msgs if " first_hosts " in m]


def _said(run, named, matched):
    return ["%s first_hosts named=%d matched=%d" % (run.prefix, named, matched)]


@pytest.mark.parametrize(
    "named, order",
    [
        (["S3"], ["S3", "S1", "W1", "S2", "S4"]),
        (["S4", "S2"], ["S4", "S2", "S1", "W1", "S3"]),
        (["S2", "W1", "S4"], ["S2", "W1", "S4", "S1", "S3"]),
        (["S1"], SHOPS),
        (SHOPS[::-1], SHOPS[::-1]),
    ],
)
def test_f01_the_named_shops_come_first(go, named, order):
    """In the order given; every other shop keeps its place, no request is added and no
    address is asked twice."""
    before, run = go(), go(",".join(_hosts(*named)))
    assert _asked(before) == _hosts(*SHOPS) and _asked(run) == _hosts(*order)
    asked = run.rig.urls()
    assert sorted(asked) == sorted(before.rig.urls()) and len(asked) == len(set(asked))
    assert _line(run) == _said(run, len(named), len(named)) and _line(before) == []


@pytest.mark.parametrize("named", ["", " ", ",", " , ,"])
def test_f02_nothing_named_is_as_before(go, named):
    before, run = go(), go(named)
    assert rty._snap(run) == rty._snap(before) and _line(run) == _line(before) == []


def test_f03_blanks_capitals_and_doubles(go):
    """Also with a line break behind the comma, and with names that are no shop."""
    four, two = _hosts("S4", "S2")
    none = ",".join("x%d.example.test" % n for n in range(6))
    run = go(" %s ,, %s,%s,\r\n\t%s," % (four.upper(), none, four, two))
    assert _asked(run) == _hosts("S4", "S2", "S1", "W1", "S3")
    assert _line(run) == _said(run, 8, 2)


@pytest.mark.parametrize("closed", ["blocked", "denied", "no feed", "another category"])
def test_f04_it_opens_no_shop(monkeypatch, caplog, closed):
    """A shop that the run leaves out stays out when it is named; it is counted."""
    d09, fw = rty._d09(), rty._d09()._mods()[1]
    rty._hra()._clean_env(monkeypatch)
    rows = [d09._merchant(host, rank=n) for n, host in enumerate(_hosts("S1", "S2"))]
    shut = d09._merchant(
        rty._h("S3"), mechanism="" if closed == "no feed" else "shopify"
    )
    if closed == "another category":
        shut["registry"][0]["categories"] = ["phones"]
    shut.update(status="blocked" if closed == "blocked" else "live")
    shut.update(deny=closed == "denied")
    d09._set(monkeypatch, FIRST, ",".join(_hosts("S3", "S2") + ["other.example.test"]))
    caplog.set_level("INFO")
    picked = [row["host"] for row, _ in fw.select_hosts([*rows, shut])]
    assert picked == _hosts("S2", "S1")
    said = "%s first_hosts named=3 matched=1" % fw.PREFIX
    assert [r.getMessage() for r in caplog.records if r.name in d09.G2_LOGGERS] == [
        said
    ]


def test_f05_a_named_shop_without_a_permission_is_not_asked(go):
    d09 = rty._d09()

    def world():
        merchants, routes = rty._world([("S1", []), ("S2", [])])
        merchants[1] = d09._merchant(rty._h("S2"), tos=None, rank=2)
        return merchants, routes

    run = go(rty._h("S2"), spec=world)
    assert _asked(run) == _hosts("S1") and _line(run) == _said(run, 1, 1)


@pytest.mark.parametrize("kind", ["shopify", "zid"])
def test_f06_a_shop_of_the_second_tier(monkeypatch, kind):
    """Of any reader, here also of one with a switch of its own. The shops that are not
    named keep their tiers."""
    d09, fw = rty._d09(), rty._d09()._mods()[1]
    rty._hra()._clean_env(monkeypatch)
    d09._set(monkeypatch, "ENABLE_FEED_WALKER_ZID", "true")
    near = [d09._merchant(rty._h(label), rank=5) for label in ("S1", "S2")]
    far = [
        d09._merchant(host, mechanism=kind, tier="gcc", rank=1)
        for host in _hosts("S3", "S4")
    ]
    d09._set(monkeypatch, FIRST, rty._h("S4"))
    picked = [row["host"] for row, _ in fw.select_hosts(near + far)]
    assert picked == _hosts("S4", "S1", "S2", "S3")


def test_f07_the_stop_after_three_no_longer_leaves_it_out(go):
    """Seven shops of one platform, six of them refuse. The last one stands behind the
    stop and is not asked; named, it is asked first and read whole."""
    spec = [("S%d" % n, NO * 3) for n in range(1, 7)] + [("S7", [])]
    before, run = go(spec=spec, stop="apply"), go(rty._h("S7"), spec=spec, stop="apply")
    assert _asked(before) == _hosts("S1", "S2", "S3")
    assert before.reason("S7", "f07") == "throttle_stop"
    assert _asked(run) == _hosts("S7", "S1", "S2", "S3")
    assert run.reason("S7", "f07") == "ok"


def test_f08_the_stop_counts_as_before(go):
    """Three named shops that refuse begin the stop as any three do: of the shops after
    them only every fifth is asked."""
    spec = [("S%d" % n, []) for n in range(1, 7)]
    spec += [("S%d" % n, NO * 3) for n in range(7, 10)]
    run = go(",".join(_hosts("S7", "S8", "S9")), spec=spec, stop="apply")
    assert _asked(run) == _hosts("S7", "S8", "S9", "S5", "S6")
    for label in ("S1", "S2", "S3", "S4"):
        assert run.reason(label, "f08") == "throttle_stop"


def test_f09_only_shops_that_are_not_in_the_run(go):
    """None of them is asked, the order is as before, and the line says it."""
    before, run = go(), go("other.example.test, https://%s/" % rty._h("S4"))
    assert run.rig.urls() == before.rig.urls() and _line(run) == _said(run, 2, 0)
