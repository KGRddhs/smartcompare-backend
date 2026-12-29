"""INC-ROB2: a robots file permits us no more than it says to us.

A ``User-agent`` line that names us beside another agent permits us nothing; what it
refuses counts. A file with more rules than are read refuses everything. The other rows
hold what a mark in front of a line, or a version behind our name, can open: it is the
file's own word. Pure rows: no request, no clock, no database; every host is invented,
under the reserved name ``example.test``.
"""

import itertools
import random

import pytest

from app.services import robots_eval as re_
from app.services import robots_registry as rr

SITE = "https://shop.example.test"
ITEM = SITE + "/products/x"
NAME, FULL = re_.NAMED_AGENT, re_.QARENBOT_UA
MARK = chr(0xFEFF)
ARABIC = "".join(map(chr, (0x628, 0x648, 0x62A)))
#: Lines that name us and nobody else.
ALONE = [
    "QarenBot",
    "qarenbot/27",
    "QarenBot 1.0",
    "QarenBot v2",
    "QarenBot/v1.0.27",
    "QarenBot (like OtherBot)",
    "QarenBot/1.0 (OtherBot; QarenBot)",
    "QarenBot (MYEZ) (OtherBot)",
    "(OtherBot) QarenBot (OtherBot",
    "QarenBot, QarenBot/2.0",
    "*QarenBot*",
    '"QarenBot";',
    FULL,
]
#: Lines that name another agent too, before us, behind us or in place of us.
BESIDE = [
    "OtherBot/2.0 (like QarenBot)",
    "Mozilla/5.0 (compatible; QarenBot/1.0; +https://bot.example.test)",
    "OtherBot, QarenBot",
    "QarenBot, OtherBot",
    "QarenBot OtherBot",
    "QarenBot/1.0,OtherBot/2.0",
    "QarenBot/1.0 OtherBot (QarenBot)",
    "QarenBot/OtherBot",
    "OtherBot|QarenBot|",
    "QarenBot and friends",
    "QarenBot (MYEZ), OtherBot",
    "QarenBot/1.0 (+https://bot.example.test) OtherBot/2.0",
    "QarenBot (a (b) c)",
    "QarenBot 360Bot",
    "QarenBot/1.0-OtherBot",
    "QarenBot/1.0b",
    "QarenBot/1.0-",
    "QarenBot (a (b)",
    "QarenBot, 008",
    "1QarenBot2",
    ARABIC + " QarenBot",
]
alone = pytest.mark.parametrize("name", ALONE)
beside = pytest.mark.parametrize("name", BESIDE)


def _file(*groups):
    """A robots body: one group per (names, lines); names are one text or several."""
    said = []
    for names, lines in groups:
        names = [names] if isinstance(names, str) else names
        said.append("\n".join(["User-agent: " + n for n in names] + list(lines)))
    return "\n\n".join(said) + "\n"


def _orders(*groups):
    return [_file(*order) for order in itertools.permutations(groups)]


def _by_name(body, path="/products/x"):
    """What the file says to us, asked by our short name and by all that we send."""
    (said,) = {re_.can_fetch(body, agent, SITE + path) for agent in (NAME, FULL)}
    return said


def _gate(body, path="/products/x"):
    """The stored verdict: our name and every agent must both be allowed."""
    verdict = rr.decide_robots(200, {}, body, [SITE + path])
    assert verdict.rules_truncated is False
    return verdict.state


def _stored(body):
    return rr.decide_robots(200, {}, body, [ITEM]).rules


# ---------------------------------------------------------------- a line beside another


@beside
def test_l01_a_permission_beside_another_agent_is_not_ours(name):
    for body in _orders((name, ["Allow: /"]), ("*", ["Disallow: /"])):
        assert _by_name(body) is False
        assert _gate(body) == "disallow"
        assert _stored(body) == {
            key: [["disallow", "/"]] for key in ("qarenbot", "star")
        }


@beside
def test_l02_nor_does_it_undo_what_the_file_says_to_us(name):
    """The seventh shape: a plain group refuses us, such a line permits."""
    for own in ("QarenBot", "QarenBot/1.0", "bot"):
        for body in _orders(
            (name, ["Allow: /"]), (own, ["Disallow: /"]), ("*", ["Disallow:"])
        ):
            assert _by_name(body) is False
            assert _gate(body) == "disallow"


@beside
def test_l03_what_it_refuses_counts(name):
    """Against a permission for every agent, a longer one, and one for a part of our name."""
    for other in (
        ("*", ["Allow: /"]),
        ("*", ["Allow: /products/", "Disallow: /cart"]),
        ("bot", ["Allow: /products/"]),
    ):
        for body in _orders((name, ["Disallow: /"]), other):
            assert _by_name(body) is False
            assert re_.can_fetch(body, "*", ITEM) is True
            assert _gate(body) == "disallow"
            assert ["disallow", "/"] in _stored(body)["qarenbot"]
    for names in ([name, "ThirdBot"], ["ThirdBot", name]):
        for body in _orders((names, ["Disallow: /"]), ("*", ["Allow: /"])):
            assert _by_name(body) is False and _gate(body) == "disallow"


@beside
def test_l04_what_every_agent_is_refused_stays_refused(name):
    for body in _orders(
        (name, ["Disallow: /cart", "Allow: /admin/open"]),
        ("*", ["Disallow: /admin", "Allow: /admin/help"]),
    ):
        said = {
            path: _by_name(body, path)
            for path in ("/cart", "/admin", "/admin/open", "/products/x")
        }
        assert said == {
            "/cart": False,
            "/admin": False,
            "/admin/open": False,
            "/products/x": True,
        }


@beside
def test_l05_beside_a_group_of_our_own_both_are_read(name):
    """Our own group speaks for the file: its longer permission stands, as in one group."""
    own = ("QarenBot/1.0", ["Allow: /products/", "Disallow: /cart"])
    for body in _orders(own, (name, ["Disallow: /", "Disallow: /products/y"])):
        assert _by_name(body) is True
        assert _by_name(body, "/products/y") is False
        assert _by_name(body, "/search") is False


@beside
def test_l06_a_line_that_refuses_nothing_changes_nothing(name):
    """An empty ``Disallow`` is a permission too, and every other rule stays in force."""
    every = ("*", ["Allow: /products/", "Disallow: /"])
    for said in (["Disallow:"], ["Allow: /"], [], ["Crawl-delay: 1"]):
        for body in _orders((name, said), every):
            assert _by_name(body) is True
            assert _by_name(body, "/cart") is False
            assert _gate(body) == "allow"
            rules = [["allow", "/products/"], ["disallow", "/"]]
            assert _stored(body) == {"qarenbot": rules, "star": rules}


def _wait(seconds):
    """The lines of a group with a wait; the empty rule ends the group."""
    return ([] if seconds is None else ["Crawl-delay: %d" % seconds]) + ["Disallow:"]


@beside
def test_l07_only_a_longer_wait_counts(name):
    for every, ours, want in ((20, 5, 20.0), (5, 20, 20.0), (None, 30, 30.0)):
        for body in _orders((name, _wait(ours)), ("*", _wait(every))):
            assert rr.parse_crawl_delay(body, NAME) == want
            assert rr.parse_crawl_delay(body, FULL) == want
            assert rr.parse_crawl_delay(body, "*") == (every and float(every))
            assert rr.decide_robots(200, {}, body, [ITEM]).crawl_delay == want
    for own, ours, want in ((10, 40, 40.0), (40, 10, 40.0)):
        for body in _orders(("QarenBot", _wait(own)), (name, _wait(ours))):
            assert rr.parse_crawl_delay(body, NAME) == want


@beside
def test_l08_our_own_line_in_the_same_group_is_enough(name):
    for names in ([name, "QarenBot"], ["qarenbot/2", name]):
        body = _file((names, ["Allow: /"]), ("*", ["Disallow: /"]))
        assert _by_name(body) is True
        assert re_._names_us_beside(re_.parse_groups(body)[0][0]) is False
    body = _file(([name, "*"], ["Allow: /products/", "Disallow: /"]))
    assert _by_name(body) is True
    assert _by_name(body, "/cart") is False


@beside
def test_l09_other_agents_read_it_as_before(name):
    body = _file((name, ["Disallow: /"]), ("ThirdBot", ["Allow: /"]))
    assert frozenset({name.lower()}) in [tokens for tokens, _ in re_.parse_groups(body)]
    for agent in ("*", "ThirdBot", "NotQarenBot", "QarenBot-Image", ""):
        assert re_.can_fetch(body, agent, ITEM) is True


@alone
def test_l10_a_line_with_our_name_alone_speaks_to_us(name):
    """Both ways; the gate still asks what every agent is told."""
    for body in _orders((name, ["Allow: /"]), ("*", ["Disallow: /"])):
        assert _by_name(body) is True
        assert _gate(body) == "disallow"
    for body in _orders((name, ["Disallow: /"]), ("*", ["Allow: /"])):
        assert _by_name(body) is False
        assert _gate(body) == "disallow"


@beside
def test_l12_beside_us_and_every_agent_in_one_group(name):
    """Its refusal is ours, so a permission of another group does not undo it; what the
    group itself permits stands, as it is said to every agent."""
    for every in ("*", "bot"):
        shut = ([name, every], ["Disallow: /"])
        for body in _orders(shut, (every, ["Allow: /products/"])):
            assert _by_name(body) is False
            assert _gate(body) == "disallow"
        both = ([every, name], ["Disallow: /", "Allow: /products/"])
        for body in _orders(both, (every, ["Allow: /search", "Disallow: /products/y"])):
            assert _by_name(body) is True
            assert _by_name(body, "/search") is False
            assert _by_name(body, "/products/y") is False
        still = ([name, every], ["Allow: /", "Disallow:"])
        for body in _orders(still, (every, ["Allow: /products/", "Disallow: /pro"])):
            assert _by_name(body) is True
            assert _by_name(body, "/promo") is False


def test_l11_no_such_line_ever_opens_an_address():
    """Files of random groups with one to three names. Nothing is open that is closed when
    the lines that name us beside another agent are not there, nor when they are read as
    our own name."""
    rnd = random.Random(20261224)
    paths = ["/", "/products/x", "/products/y", "/cart", "/admin/help"]
    rules = ["/", "/products/", "/products/x", "/cart", "/admin", "/*?q=", ""]
    names = ["*", "*", "bot", "ThirdBot", "QarenBot", "QarenBot/1.0"] + BESIDE
    closed = 0
    for _ in range(800):
        groups = [
            (
                [rnd.choice(names) for _ in range(rnd.choice([1, 1, 2, 3]))],
                [
                    "%s: %s" % (rnd.choice(["Allow", "Disallow"]), rnd.choice(rules))
                    for _ in range(rnd.randint(1, 3))
                ],
            )
            for _ in range(rnd.randint(1, 5))
        ]
        whole = _file(*groups)
        rest = [([n for n in said if n not in BESIDE], rules) for said, rules in groups]
        rest = [(said, rules) for said, rules in rest if said]
        without = _file(*rest) if rest else ""
        ours = _file(
            *(
                ([NAME if n in BESIDE else n for n in said], rules)
                for said, rules in groups
            )
        )
        for path in paths:
            said = _by_name(whole, path)
            assert _by_name(without, path) or not said, (path, whole)
            assert _by_name(ours, path) or not said, (path, whole)
            closed += _by_name(without, path) and not said
    assert closed > 150


# ------------------------------------------------------- what a mark or a version opens


@pytest.mark.parametrize("mark", ["", MARK, MARK * 2], ids=["plain", "one", "two"])
def test_o04_a_marked_permission_is_the_files_own(mark):
    body = "User-agent: *\nDisallow: /\n%sAllow: /products/\n" % mark
    assert _by_name(body) is True and _gate(body) == "allow"
    assert _by_name(body, "/cart") is False and _gate(body, "/cart") == "disallow"


@pytest.mark.parametrize("mark", ["", MARK], ids=["plain", "one"])
def test_o05_a_marked_group_of_ours_opens_by_name_only(mark):
    body = "User-agent: *\nDisallow: /\n\n%sUser-agent: QarenBot\nAllow: /\n" % mark
    assert _by_name(body) is True
    assert _gate(body) == "disallow"


def test_o06_a_longer_form_of_our_name_is_read_with_the_plain_one():
    for body in _orders(
        ("QarenBot", ["Disallow: /"]),
        ("QarenBot/1.0", ["Allow: /"]),
        ("*", ["Allow: /"]),
    ):
        assert _by_name(body) is True and _gate(body) == "allow"
    for body in _orders(("bot", ["Disallow: /"]), ("QarenBot/1.0", ["Allow: /"])):
        assert _by_name(body) is True and _gate(body) == "allow"


# ------------------------------------------------------------- a file with too many rules


def _many(count, name="OtherBot", rule="Disallow: /x%d"):
    return "User-agent: %s\n%s\n" % (name, "\n".join(rule % i for i in range(count)))


CLOSED = {key: [["disallow", "/"]] for key in ("qarenbot", "star")}


def test_m01_a_file_at_the_limit_is_read_whole():
    assert re_.MAX_RULES == 4_000
    body = _many(re_.MAX_RULES - 1) + "\nUser-agent: *\nDisallow: /last\n"
    assert _by_name(body) is True and _gate(body) == "allow"
    assert _by_name(body, "/last") is False
    assert _stored(body) == {key: [["disallow", "/last"]] for key in CLOSED}


@pytest.mark.parametrize("last", ["Disallow: /", "Allow: /", "Disallow:"])
@pytest.mark.parametrize("mark", ["", MARK], ids=["plain", "marked"])
@pytest.mark.parametrize("name", ["*", "QarenBot", "OtherBot"])
def test_m02_one_rule_more_and_it_refuses_everything(last, mark, name):
    """The eighth shape: the refusal for every agent stands behind the last rule read."""
    body = mark + _many(re_.MAX_RULES, name, "Allow: /x%d")
    assert _by_name(body) is True
    body += "\nUser-agent: *\n%s\n" % last
    for agent in (NAME, FULL, "*", "OtherBot"):
        for path in ("/", "/products/x", "/x1", "/x1?page=2"):
            assert re_.can_fetch(body, agent, SITE + path) is False
    assert _gate(body) == "disallow" and _stored(body) == CLOSED


@pytest.mark.parametrize("reader", ["salla", "zid"])
def test_m03_the_page_readers_see_the_refusal(reader):
    import importlib

    module = importlib.import_module("scripts.feed_reader_" + reader)
    assert module.fresh_rules(_many(re_.MAX_RULES + 1)) == CLOSED
    assert module.fresh_rules(_many(re_.MAX_RULES)) == {"qarenbot": [], "star": []}


def test_m04_only_rules_that_are_kept_are_counted():
    """Neither a rule above every group nor a pattern too long to be one."""
    long = "Disallow: /%s\n" % ("y" * re_.MAX_PATTERN_CHARS)
    body = "Disallow: /early\n" + _many(re_.MAX_RULES, "*") + long * 3
    assert _by_name(body) is True and _by_name(body, "/x3999") is False
    assert len(re_.parse_groups(body)[0][1]) == re_.MAX_RULES


def test_m05_its_sitemap_and_its_wait_are_still_read():
    body = "Sitemap: %s/a.xml\n%sCrawl-delay: 9\n" % (SITE, _many(4100, "*"))
    assert re_.sitemaps(body) == [SITE + "/a.xml"]
    assert rr.parse_crawl_delay(body, NAME) == 9.0
    assert re_.parse_groups(body) is not re_.parse_groups(body)


# ------------------------------------------------- the one documented exception to a rule


PAIR = "User-agent: *\nDisallow: /sparql\nDisallow: /bigdata\n"
SAME = ["Disallow: /sparql", "Disallow: /bigdata"]


def _check(body):
    from scripts import seed_kb_brands_wikidata as seed

    return seed.wdqs_exemption_check(body, seed.sparql_url())


@pytest.mark.parametrize("mark", ["", MARK, MARK * 2], ids=["plain", "one", "two"])
def test_e01_a_mark_changes_nothing_there(mark):
    every = "".join(mark + line for line in PAIR.splitlines(True))
    for body in (mark + PAIR, "# a note\n" + mark + PAIR, every):
        assert _check(body) is None
        assert _check(body + "Disallow: /\n") == "rule_set"
        named = body + "\n%sUser-agent: QarenBot/1.0\nDisallow: /sparql\n" % mark
        assert _check(named) == "named_group"


def test_e02_a_line_beside_another_agent_or_a_cut_file_ends_it():
    """As it was: a file that names us in any way is asked about anew."""
    for name in BESIDE:
        for said in (
            ["Disallow: /"],
            SAME,
            ["Disallow: /cart", "Allow: /"],
            ["Allow: /"],
        ):
            assert _check(PAIR + "\n" + _file((name, said))) == "named_group"
        assert _check(_file((["*", name], SAME))) == "named_group"
        assert _check(_file(("*", SAME), (name, ["Crawl-delay: 5"]))) == "named_group"
    assert _check(PAIR + "\n" + _many(re_.MAX_RULES)) == "named_group"
