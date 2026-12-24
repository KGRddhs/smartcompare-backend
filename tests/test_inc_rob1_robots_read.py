"""INC-ROB1: one reading for all lines of a robots file.

A byte-order mark at the start of a file is no part of the first line's key: a file saved
with one keeps all its rules, its wait and its sitemap. The ``Sitemap`` key is read like every
other key, with blanks around it. Every reader of the file sits on the same lines:
the evaluator, the robots registry's rules, wait and stored record, and the two page
readers. Pure rows: no request, no clock, no database; every host is invented, under
the reserved name ``example.test``.
"""

import hashlib
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.services import jsonld_widen as jw
from app.services import robots_eval as re_
from app.services import robots_registry as rr

SITE = "https://shop.example.test"
AGENT = re_.NAMED_AGENT
NOW = datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc)
MARK = chr(0xFEFF)
BYTES = bytes((0xEF, 0xBB, 0xBF))
#: The mark's three bytes as an answer read as Latin-1 shows them.
LATIN = BYTES.decode("latin-1")
#: "plain" is the control: a file without a mark reads as it always did.
MARKS = {
    "plain": "",
    "one": MARK,
    "latin": LATIN,
    "twice": MARK * 2,
    "both": MARK + LATIN,
    "windows-1256": BYTES.decode("cp1256"),
    "iso-8859-6": BYTES.decode("iso8859-6"),
    "ascii": BYTES.decode("ascii", "replace"),
}
BODY = (
    "User-agent: *\n"
    "Disallow: /private/\n"
    "Disallow: /*?q=\n"
    "Crawl-delay: 20\n"
    "\n"
    "Sitemap: " + SITE + "/sitemap.xml\n"
)
RULES = [["disallow", "/private/"], ["disallow", "/*?q="]]
ANSWERS = {
    "/": True,
    "/products/solen-noir": True,
    "/private/list": False,
    "/search?q=solen": False,
}
marked = pytest.mark.parametrize("mark", list(MARKS.values()), ids=list(MARKS))
both_agents = pytest.mark.parametrize("agent", [AGENT, "*"])


def _reader(name):
    import importlib

    return importlib.import_module("scripts.feed_reader_" + name)


@marked
def test_r01_the_first_group_keeps_its_rules(mark):
    groups = re_.parse_groups(mark + BODY)
    assert groups == re_.parse_groups(BODY)
    assert groups == [(frozenset({"*"}), [(False, "/private/"), (False, "/*?q=")])]


@marked
@both_agents
@pytest.mark.parametrize("path", list(ANSWERS))
def test_r02_the_answers_are_those_of_the_plain_file(mark, agent, path):
    assert re_.can_fetch(mark + BODY, agent, SITE + path) is ANSWERS[path]


@marked
def test_r03_a_group_that_names_us_is_found_on_the_first_line(mark):
    body = "User-agent: %s\nDisallow: /\n\nUser-agent: *\nAllow: /\n" % AGENT
    assert re_.can_fetch(mark + body, AGENT, SITE + "/products/x") is False
    assert re_.can_fetch(mark + body, "OtherBot", SITE + "/products/x") is True


@marked
@both_agents
def test_r04_the_wait_is_read(mark, agent):
    assert rr.parse_crawl_delay(mark + BODY, agent) == 20.0


@marked
def test_r05_the_registry_reads_the_same_rules(mark):
    assert rr._rules_of(mark + BODY) == ({"qarenbot": RULES, "star": RULES}, False)


@marked
def test_r06_the_verdict_and_the_wait_of_one_read(mark):
    urls = [SITE + "/", SITE + "/private/list"]
    verdict = rr.decide_robots(200, {}, mark + BODY, urls)
    assert (verdict.state, verdict.crawl_delay) == ("disallow", 20.0)
    assert verdict.probed == {"/": "allow", "/private/list": "disallow"}


@marked
def test_r07_the_stored_record_refuses_what_the_file_refuses(mark):
    verdict = rr.decide_robots(200, {}, mark + BODY, [SITE + "/"])
    record = rr.robots_record(verdict, NOW, SITE, "datacenter")
    row = {"status": "live", "deny": False, "robots": record, "challenge": None}
    later = NOW + timedelta(hours=1)
    got = {path: jw.rating_host_allowed(row, SITE + path, later) for path in ANSWERS}
    assert got == ANSWERS


@marked
def test_r08_a_sitemap_on_the_first_line_is_read(mark):
    body = "Sitemap: %s/a.xml\nUser-agent: *\nDisallow: /x\n" % SITE
    assert re_.sitemaps(mark + body) == [SITE + "/a.xml"]


@marked
def test_r09_what_the_first_group_allows_counts_too(mark):
    """The one answer that a mark could turn from refused to allowed: that of the plain file."""
    body = mark + "User-agent: *\nAllow: /\n\nUser-agent: *\nDisallow: /\n"
    assert re_.can_fetch(body, AGENT, SITE + "/products/x") is True
    body = mark + "User-agent: *\nAllow: /a\n\nUser-agent: *\nDisallow: /\n"
    assert re_.can_fetch(body, AGENT, SITE + "/products/x") is False


@marked
@pytest.mark.parametrize("name", ["salla", "zid"])
def test_r10_the_page_readers_see_the_rules(mark, name):
    reader = _reader(name)
    assert reader.fresh_rules(mark + BODY) == {"qarenbot": RULES, "star": RULES}
    closed = reader.fresh_rules(mark + "User-agent: *\nDisallow: /\n")
    assert reader.whole_site_disallowed(closed) is True


KEYS = ["Sitemap :", "Sitemap\t:", "SITEMAP   :", "  sitemap : ", " \tSiteMap\t :\t"]


@pytest.mark.parametrize("key", KEYS)
def test_r11_blanks_before_the_colon_of_a_sitemap(key):
    assert re_.sitemaps(key + SITE + "/a.xml") == [SITE + "/a.xml"]


def test_r12_order_and_no_repeats_with_blanks():
    body = "Sitemap : {0}/b.xml\nsitemap: {0}/a.xml\nSitemap: {0}/b.xml\n".format(SITE)
    assert re_.sitemaps(body) == [SITE + "/b.xml", SITE + "/a.xml"]


def test_r14_many_sitemap_lines_cost_little():
    body = "".join("sitemap:%x\n" % i for i in range(36_000)) + "sitemap:0\n"
    assert len(body) < re_.MAX_ROBOTS_CHARS
    start = time.perf_counter()
    assert re_.sitemaps(body) == ["%x" % i for i in range(36_000)]
    assert time.perf_counter() - start < 2


@pytest.mark.parametrize("name", ["salla", "zid"])
def test_r13_the_page_readers_use_this_sitemap_reading(name):
    """The readers ask ``robots_eval.sitemaps`` itself, no copy of it."""
    import inspect

    source = inspect.getsource(_reader(name).walk)
    assert "robots_eval.sitemaps(res.body)" in source


PLAIN = {
    "Sitemap: ": True,
    "sitemap:": True,
    "   Sitemap:  ": True,
    "Sitemapx: ": False,
    "my sitemap: ": False,
    "Site map: ": False,
    "Sitemap ": False,
    "# Sitemap: ": False,
    "# Sitemap : ": False,
    "Sitemap # : ": False,
}


@pytest.mark.parametrize("key", list(PLAIN))
def test_c01_what_is_a_sitemap_line(key):
    want = [SITE + "/a.xml"] if PLAIN[key] else []
    assert re_.sitemaps(key + SITE + "/a.xml") == want


def test_c02_a_value_keeps_its_own_colons():
    url = "https://shop.example.test:8443/a.xml?part=1:2"
    assert re_.sitemaps("Sitemap: " + url) == [url]
    assert re_.sitemaps("Sitemap: " + url + " # weekly") == [url]
    assert re_.sitemaps("Sitemap: " + url + "#part") == [url]
    assert re_.sitemaps("Sitemap: \nSitemap:\n") == []


def test_c03_the_other_keys_accept_blanks():
    body = "User-agent : *\nDisallow\t: /private/\nAllow : /\nCrawl-delay  : 12\n"
    assert re_.can_fetch(body, AGENT, SITE + "/private/a") is False
    assert re_.can_fetch(body, AGENT, SITE + "/products/a") is True
    assert rr.parse_crawl_delay(body, AGENT) == 12.0


def test_c04_the_plain_file_reads_as_before():
    assert re_.sitemaps(BODY) == [SITE + "/sitemap.xml"]
    assert rr._rules_of(BODY) == ({"qarenbot": RULES, "star": RULES}, False)
    assert rr.parse_crawl_delay(BODY, AGENT) == 20.0
    assert re_._clean_lines("a\r\nb\rc\n\nd") == ["a", "b", "c", "", "d"]


@pytest.mark.parametrize("body", ["", MARK, LATIN, MARK + "\n", MARK + "# note\n"])
def test_c05_a_file_without_rules_allows(body):
    assert re_.parse_groups(body) == []
    assert re_.sitemaps(body) == []
    assert re_.can_fetch(body, AGENT, SITE + "/x") is True
    assert rr.parse_crawl_delay(body, AGENT) is None


@pytest.mark.parametrize("mark", list(MARKS.values())[1:], ids=list(MARKS)[1:])
def test_c06_a_mark_inside_a_line_stays(mark):
    body = "User-agent: *\nDisallow: /a%sb\n# %sDisallow: /c\n" % (mark, mark)
    assert re_.parse_groups(body) == [(frozenset({"*"}), [(False, "/a%sb" % mark)])]


@pytest.mark.parametrize("mark", list(MARKS.values())[1:], ids=list(MARKS)[1:])
def test_c11_a_mark_in_front_of_a_later_line_stays(mark):
    """Only the start of the file is mended: further down the stricter reading stays."""
    body = (
        "User-agent: *\nDisallow: /admin\n%sUser-agent: OtherBot\nDisallow: /\n" % mark
    )
    assert re_._clean_lines(body)[2] == mark + "User-agent: OtherBot"
    assert re_.can_fetch(body, AGENT, SITE + "/products/x") is False


NO_MARK = {
    "one unread byte": chr(0xFFFD),
    "two unread bytes": chr(0xFFFD) * 2,
    "a cut mark": LATIN[:2],
    "its last byte": LATIN[2],
    "a cut arabic mark": BYTES.decode("iso8859-6")[:2],
}


@pytest.mark.parametrize("start", list(NO_MARK.values()), ids=list(NO_MARK))
def test_c12_what_is_no_mark_stays(start):
    assert re_._clean_lines(start + "User-agent: *") == [start + "User-agent: *"]


@pytest.mark.parametrize("body", [None, 7, b"User-agent: *\nDisallow: /\n", ["x"]])
def test_c07_what_is_not_text_has_no_lines(body):
    assert re_._clean_lines(body) == []
    assert re_.parse_groups(body) == []
    assert rr.parse_crawl_delay(body, AGENT) is None


@marked
def test_c08_the_hash_is_that_of_the_text_as_received(mark):
    verdict = rr.decide_robots(200, {}, mark + BODY, [SITE + "/"])
    assert verdict.body_sha == hashlib.sha256((mark + BODY).encode()).hexdigest()


def test_c09_the_length_bound_holds():
    filler = "#" * (re_.MAX_ROBOTS_CHARS - len("User-agent: *\n") - 1) + "\n"
    body = "User-agent: *\n" + filler + "Disallow: /\n"
    assert re_.can_fetch(body, AGENT, SITE + "/x") is True
    assert re_.can_fetch(MARK + body, AGENT, SITE + "/x") is True
    short = "User-agent: *\n" + filler[20:] + "Disallow: /\n"
    assert re_.can_fetch(short, AGENT, SITE + "/x") is False
    wait = body.replace("Disallow: /", "Crawl-delay: 9")
    assert rr.parse_crawl_delay(wait, AGENT) is None
    assert rr.parse_crawl_delay(wait.replace("#" * 30, "", 1), AGENT) == 9.0
    assert re_._clean_lines(MARK + "x" * 600_000) == ["x" * (re_.MAX_ROBOTS_CHARS - 1)]


HOSTILE = {
    "marks": MARK * 500_000 + "\n" + BODY,
    "latin marks": LATIN * 160_000 + "\n" + BODY,
    "a mark a line": (MARK + "\n") * 250_000 + BODY,
    "empty lines": "\n" * 500_000 + BODY,
    "blank keys": "Sitemap" + " " * 500_000 + ":x\n" + BODY,
}


@pytest.mark.parametrize("name", list(HOSTILE))
def test_c10_a_hostile_file_costs_little(name):
    start = time.perf_counter()
    assert re_.can_fetch(HOSTILE[name], AGENT, SITE + "/private/a") is False
    re_.sitemaps(HOSTILE[name])
    rr.parse_crawl_delay(HOSTILE[name], AGENT)
    assert time.perf_counter() - start < 10
