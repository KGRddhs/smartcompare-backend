"""KEY-READ: a key that was pasted with something around it is made clean once, at the start.

Every key in this file is invented.
"""

import ast
import asyncio
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)
import h11
import httpx
import pytest

from app.utils import clean_keys as ck

ROOT = Path(__file__).resolve().parents[1]
KEY = "invented-Key_1.2/3+4=~!"
CALLERS = "the app compares a caller's own with it; checks run by hand send it"
#: named like a key, but not one that the app sends, and why
NOT_SENT = {
    "ADMIN_API_KEY": CALLERS,
    "APPLE_SIWA_PRIVATE_KEY": "its line ends belong to it",
    "DEVICE_KEY": "half of a longer name",
    "HARNESS_SEND_ADMIN_KEY": "yes or no",
    "MEAS_ANTHROPIC_TEST_KEY": "set by hand for one measuring run",
    "P2_SHOWN_KEY": "a name in the code",
    "SEARCH_LOG_SYNTHETIC_TOKEN": CALLERS,
    "SENTRY_DSN": "an address",
    "VERDICT_CACHE_LOG_MAX_KEYS": "a number",
}
STRAY = [" ", "\n", "\r\n", "\t", "\x00", "\u00a0", "\u200b", "\u200e", "\u200f"]
STRAY += ["\u2028", "\u202c", "\u2060", "\ufeff"]


@pytest.mark.parametrize("stray", STRAY)
def test_n01_a_pasted_key_is_clean(caplog, stray):
    around = stray + " " + KEY + " " + stray
    forms = [KEY + stray, stray + KEY, stray + KEY + stray * 3, around]
    if stray != " ":
        forms.append(KEY[:9] + stray + KEY[9:])
    with caplog.at_level(logging.DEBUG):
        for form in forms:
            env = {"OPENAI_API_KEY": form}
            assert ck.clean_keys(env) is None and env == {"OPENAI_API_KEY": KEY}
    assert not caplog.records


@pytest.mark.parametrize("name", ck.SENT_KEYS)
def test_n02_every_key_that_we_send(name):
    """A line end inside a key goes too. In the one list it parts two keys."""
    env = {name: KEY[:9] + "\n" + KEY[9:] + "\n", "OTHER": " x "}
    ck.clean_keys(env)
    between = "," if name == "SERPER_API_KEYS" else ""
    assert env == {name: KEY[:9] + between + KEY[9:], "OTHER": " x "}


@pytest.mark.parametrize(
    "pasted",
    [" one, two ,\nthree\n", "one\ntwo\nthree", "\none\r\ntwo\r\n\r\nthree\u200b\r\n"],
)
def test_n03_a_list_of_keys_stays_a_list(monkeypatch, pasted):
    from app.services import api_budget_service, serper_service

    env = {"SERPER_API_KEYS": pasted, "SERPER_API_KEY": "one\n", "OTHER": pasted}
    ck.clean_keys(env)
    assert env["SERPER_API_KEY"] == "one" and env["OTHER"] == pasted
    monkeypatch.setenv("SERPER_API_KEYS", env["SERPER_API_KEYS"])
    assert serper_service._resolve_serper_keys() == ["one", "two", "three"]
    assert api_budget_service._serper_env_keys() == ["one", "two", "three"]


@pytest.mark.parametrize("name", sorted(NOT_SENT) + ["UPSTASH_REDIS_URL", "PATH"])
def test_n04_other_settings_are_left_alone(name):
    env = {name: "-----BEGIN INVENTED-----\n x \n"}
    ck.clean_keys(env)
    assert env == {name: "-----BEGIN INVENTED-----\n x \n"}


def test_n05_a_clean_or_missing_key_is_not_written():
    class Fixed(dict):
        def __setitem__(self, name, value):
            raise AssertionError(name)

    env = Fixed({name: KEY for name in ck.SENT_KEYS})
    ck.clean_keys(env)
    ck.clean_keys(Fixed(NASSER_GUEST_TOKEN="a blank inside"))
    ck.clean_keys(Fixed(SERPER_API_KEYS="one, two ,three"))
    ck.clean_keys(Fixed())
    ck.clean_keys(Fixed(OPENAI_API_KEY=""))
    assert set(env.values()) == {KEY}


def test_n06_a_key_of_blanks_is_a_missing_key():
    env = {"OPENAI_API_KEY": " \n"}
    ck.clean_keys(env)
    assert env == {"OPENAI_API_KEY": ""}


@pytest.mark.parametrize("stray", [" ", "\n", "\r\n", "\t"])
def test_n07_the_http_library_takes_only_the_clean_key(stray):
    def request(key):
        headers = [("Host", "x.example.test"), ("Authorization", "Bearer " + key)]
        return h11.Request(method="GET", target="/", headers=headers)

    env = {"OPENAI_API_KEY": KEY + stray}
    with pytest.raises(h11.LocalProtocolError):
        request(env["OPENAI_API_KEY"])
    ck.clean_keys(env)
    assert request(env["OPENAI_API_KEY"]).headers[1][1] == b"Bearer " + KEY.encode()


CHILD = """
import os
from app.services import cache_service, database_service, serper_service
from app.utils.clean_keys import SENT_KEYS
key = os.environ["INVENTED"]
print(all(os.environ[name] == key for name in SENT_KEYS))
print(cache_service.UPSTASH_REDIS_TOKEN == key)
print(database_service.SUPABASE_SERVICE_KEY == key)
print(serper_service.SERPER_API_KEY == key)
"""


JOB = """
import os
from scripts import seed_kb_batch
print(seed_kb_batch._STARTUP_ANTHROPIC_KEY == os.environ["INVENTED"])
"""


@pytest.mark.parametrize("child, said", [(CHILD, ["True"] * 4), (JOB, ["True"])])
def test_n08_a_new_process_reads_clean_keys(child, said):
    """A job may take its key before it loads anything of the app."""
    env = {
        **os.environ,
        "INVENTED": KEY,
        **{name: KEY + " \u200b\n" for name in ck.SENT_KEYS},
    }
    for name in ("UPSTASH_REDIS_URL", "SUPABASE_URL", "SENTRY_DSN"):
        env.pop(name, None)
    run, how = [sys.executable, "-c", child], {"encoding": "utf-8", "errors": "replace"}
    done = subprocess.run(
        run, cwd=ROOT, env=env, capture_output=True, timeout=120, **how
    )
    assert done.returncode == 0 and done.stdout.split() == said
    assert KEY not in done.stderr


def test_n09_every_key_that_the_code_reads_is_known():
    """A new key with a name of the usual form joins SENT_KEYS or, with its reason, NOT_SENT.
    Every quoted name counts, so one that is held in a constant is found too."""
    words = "KEYS?|TOKENS?|SECRETS?|PASSWORD|DSN"
    read = re.compile(r"[\"']([A-Z][A-Z0-9_]*_(?:%s))[\"']" % words)
    found = set()
    for folder in ("app", "scripts"):
        for path in (ROOT / folder).rglob("*.py"):
            if path != Path(ck.__file__).resolve():
                found.update(read.findall(path.read_text(encoding="utf-8")))
    found = {name for name in found if not name.startswith("ENABLE_")}
    assert set(ck.SENT_KEYS) <= found
    assert found - set(ck.SENT_KEYS) <= set(NOT_SENT)
    assert list(ck.SENT_KEYS) == sorted(ck.SENT_KEYS)


# ------------------------------------------------------- the lines that speak of a key
@pytest.mark.parametrize(
    "number, place",
    [(0, "1 of 3"), (1, "2 of 3"), (2, "3 of 3"), (None, "not in the list")],
)
def test_n10_the_used_up_line_names_the_place(monkeypatch, caplog, number, place):
    from app.services import cache_service, serper_service

    keys = ["invented%d-%s" % (n, "x" * 30) for n in range(3)]
    # blanks, repeats and empty places do not count
    pasted = " {0} , , {1} ,{0}, {2} ".format(*keys)
    monkeypatch.setenv("SERPER_API_KEYS", pasted)
    monkeypatch.setattr(cache_service, "_redis_set", lambda *a, **k: True)
    monkeypatch.setattr(serper_service, "_serper_exhausted_logged", set())
    key = "another-" + "y" * 30 if number is None else keys[number]
    with caplog.at_level(logging.WARNING):
        serper_service._mark_serper_key_exhausted(key)
        serper_service._mark_serper_key_exhausted(key)
    said = [r.getMessage() for r in caplog.records if "SERPER_KEY" in r.getMessage()]
    after = " marked exhausted (ttl=21600s); rotating to next key"
    assert said == ["SERPER_KEY_EXHAUSTED key=" + place + after]


@pytest.mark.parametrize(
    "name, said",
    [
        ("ZYTE_API_KEY", "Zyte key: set   Scrape.do token: not set"),
        ("SCRAPEDO_API_TOKEN", "Zyte key: not set   Scrape.do token: set"),
    ],
)
def test_n11_the_hand_run_script_says_set_or_not_set(name, said):
    text = (ROOT / "scripts" / "ab_render_providers.py").read_text(encoding="utf-8")
    main = next(n for n in ast.parse(text).body if getattr(n, "name", "") == "main")
    first = next(n for n in ast.walk(main) if isinstance(n, ast.Call))
    line = compile(ast.Expression(first.args[0]), "line", "eval")
    names = {
        "os": SimpleNamespace(getenv={name: KEY}.get),
        "SD": SimpleNamespace(_super_enabled=lambda: False),
    }
    assert eval(line, names) == said + "   super=False\n" and "[:6]" not in text


# ------------------------------------------- checks run by hand name the kind of an error
REFUSED = h11.LocalProtocolError("Illegal header value b'%s'" % KEY)


def test_n12_the_matrix_check():
    from scripts import bias_matrix_probe as probe

    class Client:
        async def get(self, *a, **k):
            raise REFUSED

    entry = {"id": "q1", "query": "a vs b", "category": "x"}
    out = asyncio.run(
        probe._run_one(Client(), "http://x.example.test", entry, False, 1)
    )
    assert (out["status"], out["error"]) == ("exception", "LocalProtocolError")


@pytest.mark.parametrize(
    "error, said",
    [
        (httpx.LocalProtocolError(str(REFUSED)), "transport error: LocalProtocolError"),
        (REFUSED, "unexpected error: LocalProtocolError"),
    ],
)
def test_n13_the_smoke_check(monkeypatch, error, said):
    from scripts import bundle_d_prod_smoke as smoke

    def refuse(self, *a, **k):
        raise error

    monkeypatch.setattr(httpx.Client, "send", refuse)
    results = smoke.run_probes("http://x.example.test")
    assert results and {r.error for r in results if r.error} == {said}
