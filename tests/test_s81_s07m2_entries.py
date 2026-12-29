"""S81-07m2: the text check on the link entry and on the photo entry.

With the moderation role on Claude (the switch on, consent 3 or above) each answer has one outcome:

    entry                          clear          flagged                              no answer
    photo, the names read          as today       the refusal of a photo, audited      the route goes on: one
                                                                                       product is shown, two
                                                                                       are compared
    link, the write-up and names   as today       the refusal of a comparison, one     the result of a failed
                                                  audit row, the credit refunded       verdict, the credit kept

    R01  photo names, no answer: allowed with answered False; the route shows the one product
    R02  photo names, no answer, two products: the comparison runs and its own check is asked
    R03  link, all clear: one check request; its text holds the write-up and every shown name
    R04  link, flagged: the refusal of a comparison, one audit row, the refund (POST and GET)
    R05  link, no answer: the result of a failed verdict, the credit kept
    R06  link, no answer, the winner guard on: the result of a failed verdict with the scorer's winner
    R07  link, no answer, the link mode V2 on as well: the result of a failed verdict
    R08  link, under 0.8 seconds left of its deadline: the result of a failed verdict
    R09  one constant log line per no answer, holding no word of any text; for a link also the line
         of a failed verdict, once
    R10  link, a verdict that takes most of the deadline: the result of a failed verdict
    R11  link, a page whose brand is a list: the result of a failed verdict, never an error
    R12  link, two pages of one product, flagged: the refusal of a comparison
    P01  the switch off: the recorded link body; the photo refusal of the older path
    P02  photo names flagged: the refusal of a photo, one audit row
    P03  consent 2 with the older provider allowed: switch on equals switch off on both entries
    P04  link: the one verdict call and its arguments
    P05  link, the winner guard on, all clear: the scorer's winner
    P06  link, a verdict that already failed: as before
    P07  link, the link result off: as before
    P08  photo names clear: the one product is shown
    P09  link, the link mode V2 on and the link result off: as before

No network, no database, no cache server: the fake provider and faked steps of
tests/test_s81_s07m_text_check.py and the link harness of tests/test_inc_u1_link_result.py.
Every brand, product, shop and word below is made up.
"""
import tests.test_inc_u1_link_result as u1  # noqa: I001  (first: it imports the app first)

import logging
import re

import pytest

import tests.test_s81_s06_anthropic_router as s06
import tests.test_s81_s07m_text_check as m07
from app.api import image_routes, url_routes
from app.services import audit_service
from app.utils import async_utils
from app.utils.typed_text import typed_text_code
from tests.test_inc_u1_link_result import _u1_env, client  # noqa: F401  (the fixtures)
from tests.test_s81_s06_anthropic_router import (  # noqa: F401  (the fixtures)
    _s06_env,
    consent,
    redis_fake,
)
from tests.test_s81_s07m_text_check import _fresh  # noqa: F401  (the fixture)

ANTH, css, es, osvc = s06.ANTH, s06.css, s06.es, s06.osvc
SWITCH, TIME_KNOB, PRE_V3 = m07.SWITCH, m07.TIME_KNOB, m07.PRE_V3
VW, REFUSAL = m07.VW, m07.REFUSAL

# ---------------------------------------------------------------------------
# the link: two made-up product pages
# ---------------------------------------------------------------------------
URL_A = "https://shop-a.example/p/item-one"
URL_B = "https://shop-b.example/p/item-two"
NAME_A = "Cedar nmone Eau de Parfum 100ml"
BRAND_A = "Brandalpha"
NAME_B = "Linden nmtwo Eau de Parfum 50ml"  # a page without a brand
TITLE_A = "Cedar ttone EDP | Shop A"
TITLE_B = "Linden tttwo EDP | Shop B"
SHOWN = (BRAND_A + " " + NAME_A, NAME_B)
NAME_WORDS = ("Brandalpha", "nmone", "nmtwo")
PAGE_FACTS = ("shop-a.example", "shop-b.example", "item-one", "item-two", "30.000", "45.500", "cdn.")


def _pages(price_a="30.000", price_b="45.500", rating_a="4.5", count_a="120", rating_b="4.8", count_b="300"):
    a = u1.page(TITLE_A, [u1.node(NAME_A, brand=BRAND_A, price=price_a, currency="BHD",
                                  image="https://cdn.shop-a.example/a.jpg", rating=rating_a, count=count_a)])
    b = u1.page(TITLE_B, [u1.node(NAME_B, price=price_b, currency="BHD",
                                  image="https://cdn.shop-b.example/b.jpg", rating=rating_b, count=count_b)])
    return {URL_A: u1.ok(a), URL_B: u1.ok(b)}


# The scorer prefers product 1 of these pages (cheaper, better rated, more ratings).
GUARD_PAGES = dict(price_a="60.000", price_b="20.000", rating_a="3.1", count_a="5", rating_b="4.9", count_b="900")

NO_ANSWERS = {"refusal": "refusal", "http_529": "unavailable", "bad_json": "malformed",
              "uncertain": "malformed", "hang": "timeout"}
TEXT_CHECK_LINE = re.compile(r"^\[TEXT_CHECK\] (link|photo names) no answer reason=(timeout|unavailable|malformed|"
                             r"refusal|no_time)$")

# P01: the body of the link below with the switch off (recorded at the base, clock fields left out).
OFF_DIGEST = "1c8aea4311b30623edd1d026d7794a0e3c5d4d67fe874284fc713fc4f5db81d6"


class Checks:
    """A call-through recorder on the text check and on the older check of the service."""

    def __init__(self, monkeypatch):
        self.texts = []
        self.outputs = []
        real_check, real_output = css.ContentSafetyService.check_text, css.ContentSafetyService.moderate_output

        async def check_text(service, text, limit=None):
            self.texts.append(text)
            return await real_check(service, text, limit)

        async def moderate_output(service, text):
            self.outputs.append(text)
            return await real_output(service, text)

        monkeypatch.setattr(css.ContentSafetyService, "check_text", check_text)
        monkeypatch.setattr(css.ContentSafetyService, "moderate_output", moderate_output)


class Audit:
    """Counts a content-block audit row when its write is awaited. A write handed to the background helper (in
    the modules named and in the helper's own module) is run there at once, with its label kept."""

    def __init__(self, monkeypatch, *modules):
        self.rows = []
        self.labels = []
        self._writes = []
        monkeypatch.setattr(audit_service, "log_content_blocked", self.record)
        real = async_utils.fire_and_forget

        def fire_and_forget(coro, label):
            if not any(coro is write for write in self._writes):
                return real(coro, label)
            self.labels.append(label)
            try:
                coro.send(None)
            except StopIteration:
                pass
            return None
        for module in (async_utils,) + modules:
            monkeypatch.setattr(module, "fire_and_forget", fire_and_forget)

    def record(self, layer, query_hash):
        async def _written():
            self.rows.append((layer, query_hash))
        write = _written()
        self._writes.append(write)
        return write


def _link(monkeypatch, consent, *, provider=None, verdict=None, switch="true", flag="true", guard=None, v2=None,
          pages=None, consent_value=3, extra=(), verdict_delay=None):
    """The link harness with the switch, consent and the fake provider; returns (harness, checks, audit)."""
    h = u1.full(monkeypatch, u1.H(), flag=flag, guard=guard, v2=v2, pages=pages or _pages(),
                verdict=m07._write_up(1) if verdict is None else verdict, verdict_delay=verdict_delay)
    s06._knobs(monkeypatch)
    consent.set(consent_value)
    s06._set_flag(monkeypatch, SWITCH, switch)
    for name, value in extra:
        monkeypatch.setenv(name, value)
    ANTH.default = provider or m07.Provider()
    return h, Checks(monkeypatch), Audit(monkeypatch)


def _send(client, verb="POST"):
    return u1.call(client, URL_A, URL_B, verb=verb)


def _without_write_up(response, h, winner=0):
    """The link result of a failed verdict: success, the failed verdict as the verdict step writes it, `winner`
    as the result's winner, no write-up word, the credit kept."""
    body, products = u1.products_of(response)
    assert body.get("comparison") == {"winner_index": 0, "error": es.COMPARISON_GENERATION_ERROR}, body.get(
        "comparison")
    assert body.get("winner_index") == winner, body.get("winner_index")
    assert body.get("recommendation") == "", body.get("recommendation")
    assert m07._found(body, VW) == [], m07._found(body, VW)
    assert all(p.get("pros") == [] and p.get("cons") == [] for p in products), products
    assert h.ledger.refunds == [] and h.ledger.consumes == [h.user["id"]], (h.ledger.refunds, h.ledger.consumes)
    return body


# ---------------------------------------------------------------------------
# the photo: the route over a faked vision step
# ---------------------------------------------------------------------------
ONE = [{"brand": "Brandone", "name": "Bottle nmphoto"}]
ONE_BODY = {"success": True, "action": "need_second_product", "products": ONE,
            "message": "Identified: Brandone Bottle nmphoto. Take another photo or type a product to compare with.",
            "vision_cost": 0.003}
PHOTO_REFUSAL = {"success": False, "action": "need_second_product", "products": [],
                 "message": "Sharper match coming up " + chr(0x2014) + " try a clearer photo or a different product.",
                 "vision_cost": 0.003, "code": "CONTENT_UNAVAILABLE", "layer": "vision_moderation"}


def _photo(monkeypatch, products, *, provider=None, oai_flagged=False):
    """Posts two pictures whose vision step reads `products`; returns (status, body, audit, the older provider's
    requests)."""
    from fastapi.testclient import TestClient

    from app.main import app

    async def _identify(_images):
        return {"products": [dict(p) for p in products], "cost": 0.003}

    asked = []
    fake = s06.oai_fake([], mod_store=asked)
    fake.moderations.flagged = oai_flagged
    monkeypatch.setattr(osvc, "get_client", lambda *_args, **_kwargs: fake)
    async def _search_row(*_args, **_kwargs):
        return None

    monkeypatch.setattr(image_routes, "identify_products", _identify)
    monkeypatch.setattr(image_routes, "log_search", _search_row)
    audit = Audit(monkeypatch, image_routes)
    if provider is not None:
        ANTH.default = provider
    files = [("images", (name, s06.JPEG_BYTES, "image/jpeg")) for name in ("a.jpg", "b.jpg")]
    response = TestClient(app, raise_server_exceptions=False).post("/api/v1/image/identify", files=files)
    return response.status_code, response.json(), audit, asked


def _photo_names(cause):
    """moderate_vision_output for the one product, the provider answering `cause`."""
    import asyncio

    async def _go():
        lr = m07.lr
        lr.bind_request_scope()
        return await css.get_content_safety_service().moderate_vision_output({"products": [dict(p) for p in ONE]})

    ANTH.default = m07.Provider(names=cause)
    return asyncio.run(_go())


# ===========================================================================
# R01-R02: the photo
# ===========================================================================
@pytest.mark.parametrize("cause", list(NO_ANSWERS))
def test_r01a_photo_names_no_answer_is_allowed_and_not_answered(monkeypatch, consent, cause):
    """The names read from a photo get no answer: allowed, marked as no answer, the reason word kept."""
    m07._ready(monkeypatch, consent)
    if cause == "hang":
        monkeypatch.setenv(TIME_KNOB, "0.3")
    out = _photo_names(cause)
    assert (out.allowed, out.reason, getattr(out, "answered", None)) == (True, NO_ANSWERS[cause], False)
    assert len(ANTH.calls) == 1


@pytest.mark.parametrize("cause", list(NO_ANSWERS))
def test_r01b_photo_one_product_no_answer_shows_the_product(monkeypatch, consent, cause):
    """Photo route, one product, the names get no answer: the one-product body, no audit row."""
    m07._ready(monkeypatch, consent)
    if cause == "hang":
        monkeypatch.setenv(TIME_KNOB, "0.3")
    status, body, audit, _asked = _photo(monkeypatch, ONE, provider=m07.Provider(names=cause))
    assert (status, body) == (200, ONE_BODY), (status, body)
    assert audit.rows == []
    assert len(ANTH.calls) == 1


def test_r02_photo_two_products_no_answer_runs_the_comparison(monkeypatch, consent):
    """Photo route, two products, the names get no answer: the comparison runs and its own check reads the
    write-up."""
    m07._ready(monkeypatch, consent)
    run = m07.Run(m07.Provider(names="refusal"))
    m07._install(monkeypatch, run, None, None)
    monkeypatch.setattr(image_routes, "StructuredComparisonService", lambda: run.service)
    pair = [{"brand": m07.PARSED["products"][i]["brand"], "name": m07.PARSED["products"][i]["name"]} for i in (0, 1)]
    status, body, audit, _asked = _photo(monkeypatch, pair, provider=run.provider)
    assert status == 200 and body.get("success") is True, (status, str(body)[:300])
    assert len(run.provider.about("names")) == 1
    assert len(run.provider.about("write_up")) == 1
    assert ("vision_moderation" not in [layer for layer, _hash in audit.rows]), audit.rows


# ===========================================================================
# R03-R12: the link
# ===========================================================================
def test_r03_link_all_clear_one_check_of_the_write_up_and_names(monkeypatch, client, consent):
    """Link, all clear: one check request after the verdict; its text holds every write-up word, each shown name
    and each product's full name as a line of its own; the full result."""
    h, checks, audit = _link(monkeypatch, consent)
    body, products = u1.products_of(_send(client))
    assert len(checks.texts) == 1 and len(ANTH.calls) == 1, (len(checks.texts), len(ANTH.calls))
    text = checks.texts[0]
    lines = text.split("\n")
    assert m07._found(text, VW) == list(VW)
    assert [word for word in NAME_WORDS if word in text] == list(NAME_WORDS), text
    assert all(name in lines for name in SHOWN), text
    assert all(p.get("full_name") in lines for p in products), ([p.get("full_name") for p in products], text)
    assert products[0].get("full_name") != SHOWN[0]
    assert [fact for fact in PAGE_FACTS if fact in text] == [], text
    assert len(h.gen_calls) == 1
    assert body.get("winner_index") == 1 and m07._found(body, ("vwreason",)) == ["vwreason"]
    assert audit.rows == [] and h.ledger.refunds == []


@pytest.mark.parametrize("verb", ["POST", "GET"])
def test_r04_link_flagged_gives_the_refusal_audit_row_and_refund(monkeypatch, client, consent, verb):
    """Link, the write-up is flagged: HTTP 200 with the refusal of a comparison, one audit row with the keyed code
    of the two shown names, written in the background under its own label, the credit refunded, no write-up word."""
    h, _checks, audit = _link(monkeypatch, consent, provider=m07.Provider(write_up="flagged"))
    monkeypatch.setenv("DEVICE_KEY_PEPPER", "synthetic")
    response = _send(client, verb)
    assert (response.status_code, response.json()) == (200, REFUSAL), (response.status_code, response.text[:300])
    query_hash = typed_text_code(SHOWN[0] + " vs " + SHOWN[1])
    assert query_hash and len(query_hash) == 64
    assert audit.rows == [("moderation_api", query_hash)], audit.rows
    assert audit.labels == ["audit.url_moderation_blocked"], audit.labels
    assert h.ledger.refunds == [h.user["id"]], h.ledger.refunds
    assert h.ledger.saves == []


@pytest.mark.parametrize("cause", list(NO_ANSWERS))
def test_r05_link_no_answer_gives_the_result_of_a_failed_verdict(monkeypatch, client, consent, cause):
    """Link, the write-up gets no answer: the result of a failed verdict (winner 0), no audit row, the credit
    kept."""
    h, checks, audit = _link(monkeypatch, consent, provider=m07.Provider(write_up=cause))
    if cause == "hang":
        monkeypatch.setenv(TIME_KNOB, "0.3")
    _without_write_up(_send(client), h, 0)
    assert len(checks.texts) == 1 and audit.rows == []


def test_r06_link_no_answer_with_the_guard_gives_the_scorer_winner(monkeypatch, client, consent):
    """Link, the winner guard on, the write-up gets no answer: the result of a failed verdict with the scorer's
    winner (the model named the other product)."""
    h, checks, _audit = _link(monkeypatch, consent, provider=m07.Provider(write_up="refusal"), guard="true",
                              verdict=m07._write_up(0), pages=_pages(**GUARD_PAGES))
    _without_write_up(_send(client), h, 1)
    assert len(checks.texts) == 1


def test_r07_link_no_answer_with_link_mode_v2(monkeypatch, client, consent):
    """Link, the link mode V2 on as well, the write-up gets no answer: the result of a failed verdict."""
    h, checks, _audit = _link(monkeypatch, consent, provider=m07.Provider(write_up="refusal"), v2="true")
    _without_write_up(_send(client), h, 0)
    assert len(checks.texts) == 1


def test_r08_link_under_the_least_time_left_gives_the_result_of_a_failed_verdict(monkeypatch, client, consent):
    """Link, the margin kept free at the end of the deadline raised to leave under 0.8 seconds for the check: the
    result of a failed verdict."""
    monkeypatch.setattr(url_routes, "_URL_COMPARE_DEADLINE_SECONDS", 10.0)
    monkeypatch.setattr(u1.ues, "LINK_CHECK_MARGIN_SECONDS", 9.5, raising=False)
    h, checks, _audit = _link(monkeypatch, consent)
    _without_write_up(_send(client), h, 0)
    assert len(checks.texts) == 1 and ANTH.calls == [], (len(checks.texts), len(ANTH.calls))


def _text_check_records(caplog):
    return [r for r in caplog.records if r.getMessage().startswith("[TEXT_CHECK]")]


FAILED_VERDICT_LINE = "[URL] verdict generation failed; delivering a degraded link result"


def test_r09a_link_no_answer_one_constant_line(monkeypatch, client, consent, caplog):
    """Link, no answer: exactly one text-check line, constant words and the reason word, and the line of a failed
    verdict once; no line holds a word of the write-up."""
    caplog.set_level(logging.INFO)
    h, _checks, _audit = _link(monkeypatch, consent, provider=m07.Provider(write_up="refusal"))
    _without_write_up(_send(client), h, 0)
    lines = [r.getMessage() for r in _text_check_records(caplog)]
    assert lines == ["[TEXT_CHECK] link no answer reason=refusal"], lines
    assert all(TEXT_CHECK_LINE.match(line) for line in lines)
    messages = [r.getMessage() for r in caplog.records]
    assert [m for m in messages if m07._found(m, VW)] == []
    assert [m for m in messages if m == FAILED_VERDICT_LINE] == [FAILED_VERDICT_LINE], messages


def test_r09b_photo_no_answer_one_constant_line(monkeypatch, consent, caplog):
    """Photo, no answer on the names: exactly one text-check line, constant words and the reason word; it holds no
    name."""
    caplog.set_level(logging.INFO)
    m07._ready(monkeypatch, consent)
    status, body, _audit, _asked = _photo(monkeypatch, ONE, provider=m07.Provider(names="bad_json"))
    assert (status, body) == (200, ONE_BODY), (status, body)
    lines = [r.getMessage() for r in _text_check_records(caplog)]
    assert lines == ["[TEXT_CHECK] photo names no answer reason=malformed"], lines
    assert all("nmphoto" not in line and "Brandone" not in line for line in lines)


def test_r10_link_slow_verdict_gives_the_result_of_a_failed_verdict(monkeypatch, client, consent):
    """Link, the deadline at 4 seconds and a verdict step of 2.3 seconds: the time the verdict took counts, so
    under 0.8 seconds are left for the check; the result of a failed verdict, never the time-out."""
    monkeypatch.setattr(url_routes, "_URL_COMPARE_DEADLINE_SECONDS", 4.0)
    h, checks, _audit = _link(monkeypatch, consent, verdict_delay=2.3)
    _without_write_up(_send(client), h, 0)
    assert len(checks.texts) == 1 and ANTH.calls == [], (len(checks.texts), len(ANTH.calls))


def test_r11_link_brand_as_a_list_gives_the_result_of_a_failed_verdict(monkeypatch, client, consent, caplog):
    """Link, a page whose brand is a list: the names cannot be built, so the check has no answer; the result of
    a failed verdict, one constant line, never an error."""
    caplog.set_level(logging.INFO)
    pages = _pages()
    node_a = u1.node(NAME_A, price="30.000", currency="BHD", image="https://cdn.shop-a.example/a.jpg",
                     rating="4.5", count="120")
    node_a["brand"] = [{"@type": "Brand", "name": BRAND_A}]
    pages[URL_A] = u1.ok(u1.page(TITLE_A, [node_a]))
    h, checks, audit = _link(monkeypatch, consent, pages=pages)
    _without_write_up(_send(client), h, 0)
    assert checks.texts == [] and ANTH.calls == [] and audit.rows == []
    lines = [r.getMessage() for r in _text_check_records(caplog)]
    assert lines == ["[TEXT_CHECK] link no answer reason=unavailable"], lines


def test_r12_link_two_pages_of_one_product_flagged_gives_the_refusal(monkeypatch, client, consent):
    """Link, two pages of one product with the result gate on, the write-up flagged: the refusal of a comparison,
    one audit row, the credit refunded."""
    pages = _pages()
    pages[URL_B] = u1.ok(u1.page(TITLE_B, [u1.node(NAME_A, brand=BRAND_A, price="31.000", currency="BHD",
                                                   image="https://cdn.shop-b.example/b.jpg", rating="4.4",
                                                   count="80")]))
    h, _checks, audit = _link(monkeypatch, consent, provider=m07.Provider(write_up="flagged"), pages=pages,
                              extra=(("ENABLE_RESULT_GATE", "true"),))
    response = _send(client)
    assert (response.status_code, response.json()) == (200, REFUSAL), (response.status_code, response.text[:300])
    assert [layer for layer, _hash in audit.rows] == ["moderation_api"], audit.rows
    assert h.ledger.refunds == [h.user["id"]], h.ledger.refunds


# ===========================================================================
# P01-P09: what stays as it is
# ===========================================================================
OFF_VALUES = [None, "", "false", "0"]
OFF_IDS = ["unset", "empty", "false", "zero"]
EVERY_OTHER = (("ENABLE_URL_MODE_V2", "true"), ("ENABLE_URL_WINNER_GUARD", "true"),
               ("ENABLE_OPENAI_EGRESS_STOP", "true"), (m07.SECOND_MODEL, "true"), (PRE_V3, "true"))


@pytest.mark.parametrize("value", OFF_VALUES, ids=OFF_IDS)
def test_p01a_switch_off_link_keeps_the_body(monkeypatch, client, consent, value):
    """The switch off, every other switch on, consent 3: the recorded body and the calls as before."""
    h, checks, audit = _link(monkeypatch, consent, switch=value, extra=EVERY_OTHER)
    body, _products = u1.products_of(_send(client))
    assert checks.texts == [] and checks.outputs == [] and ANTH.calls == []
    assert m07._digest(body) == OFF_DIGEST, m07._digest(body)
    assert audit.rows == [] and h.ledger.refunds == []


@pytest.mark.parametrize("value", OFF_VALUES, ids=OFF_IDS)
def test_p01b_switch_off_photo_flagged_by_the_older_provider(monkeypatch, consent, value):
    """The switch off: the older provider flags the names; the refusal of a photo, one audit row."""
    m07._ready(monkeypatch, consent)
    s06._set_flag(monkeypatch, SWITCH, value)
    status, body, audit, asked = _photo(monkeypatch, ONE, oai_flagged=True)
    assert (status, body) == (200, PHOTO_REFUSAL), (status, body)
    assert [layer for layer, _hash in audit.rows] == ["vision_moderation"]
    assert len(asked) == 1 and ANTH.calls == []


def test_p02_photo_names_flagged_gives_the_refusal(monkeypatch, consent):
    """The switch on, the names are flagged: the refusal of a photo, one audit row, one request."""
    m07._ready(monkeypatch, consent)
    monkeypatch.setenv("DEVICE_KEY_PEPPER", "synthetic")
    status, body, audit, _asked = _photo(monkeypatch, ONE, provider=m07.Provider(names="flagged"))
    assert (status, body) == (200, PHOTO_REFUSAL), (status, body)
    code = typed_text_code("Brandone Bottle nmphoto")
    assert code and audit.rows == [("vision_moderation", code)], audit.rows
    assert len(ANTH.calls) == 1


def test_p03a_consent_two_link_switch_on_equals_off(monkeypatch, client, consent):
    """Consent 2 with the older provider allowed: the link body with the switch on equals the body with it off."""
    _h, checks, _audit = _link(monkeypatch, consent, consent_value=2, extra=((PRE_V3, "true"),))
    on, _ = u1.products_of(_send(client))
    monkeypatch.delenv(SWITCH)
    off, _ = u1.products_of(_send(client))
    assert m07._plain(on) == m07._plain(off)
    assert checks.texts == [] and ANTH.calls == []


def test_p03b_consent_two_photo_switch_on_equals_off(monkeypatch, consent):
    """Consent 2 with the older provider allowed: the photo body with the switch on equals the body with it off."""
    m07._ready(monkeypatch, consent)
    consent.set(2)
    monkeypatch.setenv(PRE_V3, "true")
    on = _photo(monkeypatch, ONE)[:2]
    monkeypatch.delenv(SWITCH)
    off = _photo(monkeypatch, ONE)[:2]
    assert on == off == (200, ONE_BODY), (on, off)
    assert ANTH.calls == []


def test_p04_link_one_verdict_call_and_its_arguments(monkeypatch, client, consent):
    """Link, the switch on, all clear: the verdict is asked once, with the resolved category only."""
    h, _checks, _audit = _link(monkeypatch, consent)
    u1.products_of(_send(client))
    assert h.gen_calls == [{"category": "fragrances"}], h.gen_calls


def test_p05_link_guard_all_clear_gives_the_scorer_winner(monkeypatch, client, consent):
    """Link, the winner guard on, the switch on, all clear: the scorer's winner."""
    _h, _checks, _audit = _link(monkeypatch, consent, guard="true", verdict=m07._write_up(0),
                                pages=_pages(**GUARD_PAGES))
    body, _ = u1.products_of(_send(client))
    assert body.get("winner_index") == 1, body.get("winner_index")
    assert "error" not in (body.get("comparison") or {})


def test_p06_link_failed_verdict_as_before(monkeypatch, client, consent):
    """Link, the switch on, the verdict already failed: as before, the result of a failed verdict."""
    h, checks, _audit = _link(monkeypatch, consent, verdict=u1.VERDICT_ERROR)
    _without_write_up(_send(client), h, 0)
    assert checks.texts == [] and ANTH.calls == []


def test_p07_link_result_off_as_before(monkeypatch, client, consent):
    """The link result off, the switch on: the result as before."""
    _h, checks, _audit = _link(monkeypatch, consent, flag=None)
    response = _send(client)
    assert response.status_code == 200, response.text[:300]
    body = response.json()
    assert body.get("success") is True and body.get("winner_index") == 1
    assert m07._found(body, VW) == list(VW)
    assert checks.texts == [] and ANTH.calls == []


def test_p08_photo_names_clear_shows_the_product(monkeypatch, consent):
    """The switch on, the names are clear: the one-product body, one request, no audit row."""
    m07._ready(monkeypatch, consent)
    status, body, audit, _asked = _photo(monkeypatch, ONE, provider=m07.Provider())
    assert (status, body) == (200, ONE_BODY), (status, body)
    assert audit.rows == [] and len(ANTH.calls) == 1


def test_p09_link_mode_v2_with_the_link_result_off_as_before(monkeypatch, client, consent):
    """The link mode V2 on, the link result off, the switch on: the result as before."""
    _h, checks, _audit = _link(monkeypatch, consent, flag=None, v2="true")
    response = _send(client)
    assert response.status_code == 200, response.text[:300]
    body = response.json()
    assert body.get("success") is True and body.get("winner_index") == 1
    assert m07._found(body, VW) != []
    assert checks.texts == [] and ANTH.calls == []
