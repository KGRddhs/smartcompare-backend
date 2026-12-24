"""INC-ROB1: one reading for all lines of a robots file.

A byte-order mark in front of a line is no part of its key: a file saved with one keeps
all its rules, its wait and its sitemap, also where another text stands in front of it. A
``User-agent`` line that holds our name as a word of its own means us. The ``Sitemap``
key is read like every other key, with blanks around it. Every reader of the file sits on
the same lines: the evaluator, the robots registry's rules, wait and stored record, and
the two page readers. Pure rows: no request, no clock, no database; every host is invented, under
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


#: What a network puts in front of a shop's own file: a group for every agent, one for another.
FRONT = "User-agent: *\nAllow: /\n\nUser-agent: OtherBot\nDisallow: /\n\n"


@marked
def test_r15_a_file_behind_another_text_keeps_its_rules(mark):
    """The mark then stands on a later line; all readers give the answers without one."""
    body = FRONT + mark + BODY
    assert re_.parse_groups(body) == re_.parse_groups(FRONT + BODY)
    for path, want in ANSWERS.items():
        assert re_.can_fetch(body, AGENT, SITE + path) is want
        assert re_.can_fetch(body, "*", SITE + path) is want
        assert re_.can_fetch(body, "OtherBot", SITE + path) is False
    assert rr.parse_crawl_delay(body, AGENT) == 20.0
    rules = [["allow", "/"]] + RULES
    assert rr._rules_of(body) == ({"qarenbot": rules, "star": rules}, False)
    assert _reader("salla").fresh_rules(body) == {"qarenbot": rules, "star": rules}


@marked
def test_r16_a_later_line_that_closes_the_site(mark):
    body = FRONT + mark + "User-agent: *\nDisallow: /products.json\n"
    assert re_.can_fetch(body, AGENT, SITE + "/products.json") is False
    verdict = rr.decide_robots(200, {}, body, [SITE + "/products.json"])
    assert verdict.state == "disallow"


@marked
def test_r17_a_marked_line_ends_the_group_of_every_agent(mark):
    """The other direction: what follows is said to another agent only, as without a mark."""
    body = (
        "User-agent: *\nDisallow: /admin\n%sUser-agent: OtherBot\nDisallow: /\n" % mark
    )
    assert re_._clean_lines(body)[2] == "User-agent: OtherBot"
    assert re_.can_fetch(body, AGENT, SITE + "/products/x") is True
    assert re_.can_fetch(body, AGENT, SITE + "/admin") is False
    assert re_.can_fetch(body, "OtherBot", SITE + "/products/x") is False


@marked
@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"])
def test_r18_every_key_behind_a_mark(mark, end):
    body = end.join(mark + line for line in BODY.split("\n"))
    assert re_.parse_groups(body) == re_.parse_groups(BODY)
    assert re_.sitemaps(body) == [SITE + "/sitemap.xml"]
    assert rr.parse_crawl_delay(body, AGENT) == 20.0


OURS = {
    "with a version": "QarenBot/1.0",
    "another version": "qarenbot/27",
    "a blank": "QarenBot 1.0",
    "all that we send": re_.QARENBOT_UA,
    "in brackets": "Mozilla/5.0 (compatible; QARENBOT/1.0; +https://bot.example.test)",
    "beside another": "OtherBot, QarenBot",
    "beside numbers": "1QarenBot2",
    "the name alone": "QarenBot",
}


@pytest.mark.parametrize("name", list(OURS))
def test_r19_a_line_that_holds_our_name_means_us(name):
    said = "User-agent: %s\nCrawl-delay: 30\nDisallow: /\n" % OURS[name]
    for body in (
        "User-agent: *\nAllow: /\n\n" + said,
        said + "\nUser-agent: *\nAllow: /\n",
    ):
        assert re_.can_fetch(body, AGENT, SITE + "/products/x") is False
        assert re_.can_fetch(body, re_.QARENBOT_UA, SITE + "/products/x") is False
        assert re_.can_fetch(body, "*", SITE + "/products/x") is True
        assert re_.can_fetch(body, "OtherBot", SITE + "/products/x") is True
        assert rr.parse_crawl_delay(body, AGENT) == 30.0
        assert rr.parse_crawl_delay(body, "*") is None
        verdict = rr.decide_robots(200, {}, body, [SITE + "/"])
        assert verdict.state == "disallow"
        assert _reader("zid").fresh_rules(body)["qarenbot"] == [["disallow", "/"]]


OTHERS = [
    "NotQarenBot",
    "My-QarenBot",
    "our_qarenbot/1.0",
    "QarenBots",
    "QarenBot-Image",
    "QarenBot_x/2",
]


@pytest.mark.parametrize("name", OTHERS)
def test_r21_a_name_that_ours_is_a_part_of_is_not_ours(name):
    """What such a line allows or refuses is said to that name only."""
    ours, rest = "User-agent: %s\nCrawl-delay: 30\n%s: /\n", "User-agent: *\n%s: /\n"
    for own, every, answer in (
        ("Allow", "Disallow", False),
        ("Disallow", "Allow", True),
    ):
        for body in (
            ours % (name, own) + "\n" + rest % every,
            rest % every + "\n" + ours % (name, own),
        ):
            assert frozenset({name.lower()}) in [g[0] for g in re_.parse_groups(body)]
            assert re_.can_fetch(body, AGENT, SITE + "/products/x") is answer
            assert re_.can_fetch(body, re_.QARENBOT_UA, SITE + "/products/x") is answer
            assert re_.can_fetch(body, name, SITE + "/products/x") is not answer
            assert rr.parse_crawl_delay(body, AGENT) is None
            assert rr.parse_crawl_delay(body, name) == 30.0


def test_r20_our_groups_are_read_together():
    body = (
        "User-agent: QarenBot\nDisallow: /a\n\nUser-agent: QarenBot/1.0\nDisallow: /b\n"
    )
    for agent in (AGENT, re_.QARENBOT_UA):
        assert re_.can_fetch(body, agent, SITE + "/a") is False
        assert re_.can_fetch(body, agent, SITE + "/b") is False
        assert re_.can_fetch(body, agent, SITE + "/c") is True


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


NOT_OURS = ["OtherBot/1.0", "Qaren/1.0", "Mozilla/5.0", "Qaren Bot", "QarenBo", "*"]


@pytest.mark.parametrize("name", NOT_OURS)
def test_c11_other_names_stay_as_written(name):
    body = "User-agent: %s\nCrawl-delay: 9\nDisallow: /x\n" % name
    assert re_.parse_groups(body) == [(frozenset({name.lower()}), [(False, "/x")])]
    assert rr._delay_groups(body) == [(frozenset({name.lower()}), [9.0])]
    # a group for every agent, and one for a part of our name, speak to us as before
    want = name not in ("*", "QarenBo")
    assert re_.can_fetch(body, AGENT, SITE + "/x") is want


NO_MARK = {
    "one unread byte": chr(0xFFFD),
    "two unread bytes": chr(0xFFFD) * 2,
    "a cut mark": LATIN[:2],
    "its last byte": LATIN[2],
    "a cut arabic mark": BYTES.decode("iso8859-6")[:2],
}


@pytest.mark.parametrize("start", list(NO_MARK.values()), ids=list(NO_MARK))
def test_c12_what_is_no_mark_stays(start):
    lines = [start + "User-agent: *", "", start + "Disallow: /"]
    assert re_._clean_lines("\n".join(lines)) == lines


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
    "marks on each line": (LATIN * 30 + "\n") * 5_000 + BODY,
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
