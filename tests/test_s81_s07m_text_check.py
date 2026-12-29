"""S81-07m TEXT-CHECK: one outcome per answer of the text check of a comparison.

Two texts are checked: the write-up (every sentence of the verdict, with the two product
names) and the review text of the two products. Each answer has one outcome:

    answer       write-up                                   review text
    clear        delivered                                  delivered
    flagged      "We don't compare this category"           left out
    no answer    the result arrives without the write-up    left out

"No answer": the model declines, the provider fails or is paused, the spend cap is reached,
the reply is malformed or undecided, a stray error, or the time is over.

Every comparison runs the real entries over faked steps (parser, searches, prices, specs, reviews, pictures, verdict,
audit writer) and a fake provider that knows the two texts by their made-up words: no
network, no database, no cache server.
"""
import asyncio
import copy
import hashlib
import inspect
import json
import logging
import os
import time
import types

import pytest

import tests.test_s81_s06_anthropic_router as s06
from app.services import audit_service, scoring_service
from app.services import llm_router as lr
from app.utils.typed_text import typed_text_code
from tests.test_s81_s06_anthropic_router import (  # noqa: F401  (the fixtures)
    _s06_env,
    consent,
    redis_fake,
)

ANTH, budget, css, es, osvc, scs = s06.ANTH, s06.abs_, s06.css, s06.es, s06.osvc, s06.scs

SWITCH = "ENABLE_ANTHROPIC_MODERATION"
SECOND_MODEL = "ENABLE_SONNET_ESCALATION"
PRE_V3 = "ENABLE_OPENAI_PRE_V3"
EGRESS_STOP = "ENABLE_OPENAI_EGRESS_STOP"
STREAM_DEADLINE = "ENABLE_FULL_STREAM_DEADLINE"
TIME_KNOB = "ANTHROPIC_MODERATION_TIMEOUT_SECONDS"
OTHER_SWITCHES = (
    "ENABLE_ANTHROPIC_TEXT", "ENABLE_ANTHROPIC_VERDICT", "ENABLE_ANTHROPIC_VISION",
    "ENABLE_ANTHROPIC_CRITIC", "ENABLE_LLM_SPEND_BREAKER", "ENABLE_PHASE2_RESIDUAL_GUARD",
    "ENABLE_REQUEST_CONTEXT_HEADERS", SECOND_MODEL, PRE_V3, EGRESS_STOP,
)
MACHINE_PREFIXES = ("ENABLE_", "ANTHROPIC_", "OPENAI_MODEL_", "LLM_", "PHASE2_", "IMAGE_",
                    "PARSE_", "UNIFIED_SEARCH_", "DEBUG_", "EVAL_")

QUERY = "iPhone 15 vs Galaxy S24"
BRANDS = ("Apple", "Samsung")
NAMES = ("Apple iPhone 15", "Samsung Galaxy S24")
PARSED = {"comparison_type": "value", "products": [
    {"brand": "Apple", "name": "iPhone 15", "variant": None, "category": "electronics",
     "search_query": "Apple iPhone 15"},
    {"brand": "Samsung", "name": "Galaxy S24", "variant": None, "category": "electronics",
     "search_query": "Samsung Galaxy S24"}]}
PRICES = {
    "Apple": {"amount": 265.0, "title": "Apple iPhone 15", "retailer": "Shop A",
              "url": "https://shop-a.example.com/product/iphone-15"},
    "Samsung": {"amount": 245.0, "title": "Samsung Galaxy S24", "retailer": "Shop B",
                "url": "https://shop-b.example.com/product/galaxy-s24"},
}
REFUSAL = {"success": False, "error": "We don't compare this category",
           "code": "CONTENT_UNAVAILABLE", "layer": "moderation_api"}
NEUTRAL_SUMMARY = {"overall_sentiment": "mixed", "consensus": "", "highlights": [],
                   "review_volume": "minimal", "agreement_level": "moderate"}

# One made-up word in each text field: VW in the write-up, RW in the review text.
VW = ("vwdeclared", "vwreason", "vwtradeoff", "vwvaluezero", "vwvalueone", "vwbuyerzero", "vwbuyerone",
      "vwprozero", "vwconzero", "vwproone", "vwconone", "vwedgezero", "vwedgeone", "vwshared",
      "vwfocus", "vwinsight")
RW = tuple("rw" + field + slot for slot in ("zero", "one")
           for field in ("consensus", "plus", "minus", "praise", "issue"))
REVIEW_FIELDS = {"review_summary", "common_praises", "common_complaints"}

# The recorded steps and results of the same two phones.
PLAIN_TEXT = (
    "The vwdeclared phone Its vwreason screen stays bright outdoors The other one has a vwtradeoff "
    "battery A vwvaluezero choice in Bahrain A vwvalueone choice in Bahrain "
    "Apple iPhone 15 Samsung Galaxy S24")
PLAIN_DIGESTS = {
    "rest": "47fdab3ca3ebe6f65850df19038c5c581ed6dfbad303060c9b3d952a9a7efe0a",
    "stream": "3cbf7ccb43f62c8719f10447ab9adc58cc89252e3af0d66f6090432668e2918f",
}
CLOCK_FIELDS = frozenset({
    "elapsed_ms", "elapsed_seconds", "timestamp", "generated_at", "created_at", "started_at", "cached_at",
    "fetched_at", "at", "stage_timings_ms", "orchestrator_timings_ms", "request_id", "price_table_as_of"})


def _write_up(winner):
    """A verdict of the production shape."""
    return {
        "winner_index": winner,
        "winner_declaration": "The vwdeclared phone",
        "winner_reason": "Its vwreason screen stays bright outdoors",
        "key_tradeoff": "The other one has a vwtradeoff battery",
        "value_context": {"product_0": "A vwvaluezero choice in Bahrain",
                          "product_1": "A vwvalueone choice in Bahrain"},
        "best_for": {"product_0": "People who take vwbuyerzero photos",
                     "product_1": "People who make vwbuyerone calls"},
        "product_0_pros": ["A vwprozero camera with a long zoom"],
        "product_0_cons": ["A vwconzero charger is sold apart"],
        "product_1_pros": ["A vwproone screen with thin edges"],
        "product_1_cons": ["A vwconone finish that shows marks"],
        "specs_comparison": {"product_0_advantages": ["vwedgezero camera"],
                             "product_1_advantages": ["vwedgeone screen"],
                             "similar": ["vwshared storage"]},
        "personalized_insights": [
            {"focus_area": "vwfocus", "product_index": 0, "insight": "A vwinsight zoom for concerts"}],
    }


def _review(slot):
    """A stored review object of the production shape."""
    end = ("zero", "one")[slot]
    return {
        "average_rating": 4.4,
        "total_reviews": 210,
        "review_summary": {
            "overall_sentiment": "positive",
            "consensus": "Owners mention a rwconsensus" + end + " screen and steady speed",
            "highlights": [
                {"point": "The rwplus" + end + " battery lasts through a long day", "sentiment": "positive"},
                {"point": "The rwminus" + end + " charger is sold apart in most shops", "sentiment": "negative"}],
            "review_volume": "moderate",
            "agreement_level": "strong",
        },
        "source_ratings": [],
        "common_praises": ["The rwpraise" + end + " battery lasts through a long day of calls and maps"],
        "common_complaints": ["There is an issue with the rwissue" + end + " charger that is sold apart in shops"],
    }


def _found(payload, words):
    """The words a payload holds, in their own order."""
    text = payload if isinstance(payload, str) else json.dumps(payload, default=str)
    return [word for word in words if word in text]


# ---------------------------------------------------------------------------
# the fake provider
# ---------------------------------------------------------------------------
SECONDS = {"slow": 0.8, "uncertain_slow": 1.0, "hang": 3.0}
REPLIES = {
    "flagged": {"flagged": True, "category": "violence"},
    "flagged_text": {"flagged": "true"},
    "uncertain": {"uncertain": True},
    "uncertain_slow": {"uncertain": True},
    "uncertain_flagged": {"uncertain": True, "flagged": True, "category": "violence"},
}


async def _answer(name):
    """One answer of the provider: clear, late, declined, failed or malformed."""
    if name == "never":
        await asyncio.Event().wait()
    await asyncio.sleep(SECONDS.get(name, 0.0))
    if name == "http_529":
        raise s06.OverloadedError("busy")
    if name == "http_429":
        raise s06.RateLimitError("busy")
    if name == "http_401":
        raise s06.APIStatusError("refused", status_code=401)
    if name == "refusal":
        return s06.c_msg("", stop="refusal")
    if name == "bad_json":
        return s06.c_msg("not json")
    return s06.c_msg(json.dumps(
        {"flagged": False, "category": "none", "uncertain": False, **REPLIES.get(name, {})}))


class Provider:
    """Answers the two texts as told and records what it was asked, when, and the frames sent so far."""

    def __init__(self, write_up="clear", reviews="clear", names="clear"):
        self.answers = {"write_up": write_up, "reviews": reviews, "names": names}
        self.asked = []
        self.frames = []

    async def __call__(self, request):
        text = request["messages"][0]["content"]
        about = "reviews" if _found(text, RW) else "write_up" if _found(text, VW) else "names"
        self.asked.append(types.SimpleNamespace(
            about=about, text=text, at=time.monotonic(), frames=list(self.frames)))
        return await _answer(self.answers[about])

    def about(self, subject):
        return [item for item in self.asked if item.about == subject]


# ---------------------------------------------------------------------------
# one comparison over faked steps
# ---------------------------------------------------------------------------
def _as_sent(payload):
    return json.loads(json.dumps(payload, default=str))


class Run:
    """One comparison: what it returned and what the faked steps saw."""

    def __init__(self, provider):
        self.provider = provider
        self.service = scs.StructuredComparisonService()
        self.reviews = {brand: _review(slot) for slot, brand in enumerate(BRANDS)}
        self.frames = provider.frames = []
        self.body = None
        self.audit_rows = []
        self.verdict_at = None
        self.seconds = None

    @property
    def result(self):
        if self.body is not None:
            return self.body
        return self.frames[-1][1] if self.frames else {}


def _install(monkeypatch, run, verdict, pictures):
    svc = run.service

    async def _parse(_query):
        return copy.deepcopy(PARSED), {"prompt_tokens": 100, "completion_tokens": 50}

    async def _generate(*_args, **kwargs):
        if verdict is not None:
            await verdict(svc)
        run.verdict_at = time.monotonic()
        return _write_up(kwargs.get("score_winner_index") or 0), {"prompt_tokens": 7, "completion_tokens": 3}

    async def _category(*_args, **_kwargs):
        return "electronics"

    async def _search(query, num_results=10, **_kwargs):
        return {"organic": [{"title": "T " + query[:20], "link": "https://example.com/a",
                             "snippet": "spec sheet battery 4000 mAh"}]}

    async def _specs(*_args, **_kwargs):
        return {"battery_mah": 4000, "storage_gb": 128, "display_size_in": 6.1}

    async def _price(brand, *_args, **_kwargs):
        return {"currency": "BHD", "estimated": False, "source_method": "local_bhd", "in_stock": True,
                **PRICES[brand]}

    async def _reviews(brand, *_args, **_kwargs):
        return run.reviews[brand]

    async def _rating(*_args, **_kwargs):
        return {"rating": 4.5, "review_count": 210, "rating_verified": True,
                "rating_source": {"name": "example", "url": "https://example.com/r"}}

    async def _picture(full_name, *_args, **_kwargs):
        return "https://pictures.example.com/" + full_name.lower().replace(" ", "-") + ".jpg"

    async def _nothing(*_args, **_kwargs):
        return {}

    async def _audit(event_type, user_id=None, ip_address=None, endpoint=None, details=None):
        run.audit_rows.append((event_type, details))

    monkeypatch.setattr(scs, "parse_product_query", _parse)
    monkeypatch.setattr(scs, "generate_comparison", _generate)
    monkeypatch.setattr(scs, "reconcile_pair_fairness", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(scs, "classify_category_llm", _category)
    monkeypatch.setattr(scs, "get_scoring_service", scoring_service.ScoringService)
    monkeypatch.setattr(scs, "search_web", _search)
    monkeypatch.setattr(scs, "tier2_fill_non_negotiables", _nothing)
    monkeypatch.setattr(scs, "tier3_synthesize_non_negotiables", _nothing)
    monkeypatch.setattr(scs, "collect_retailer_ratings", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(scs, "get_product_image_url", _picture)
    monkeypatch.setattr(audit_service, "log_audit_event", _audit)
    monkeypatch.setattr(osvc, "get_client", lambda *_args, **_kwargs: s06.oai_fake([]))
    svc._get_specs = _specs
    svc._get_price = _price
    svc._get_reviews = _reviews
    svc._get_verified_rating = _rating
    svc._smart_fallback_extract = _nothing
    if pictures is not None:
        svc._late_image_bind = pictures


async def _rest(run):
    run.body = _as_sent(await run.service.compare_from_text(QUERY, region="bahrain", nocache=True))


async def _stream(run):
    async for name, payload in run.service.compare_from_text_streaming(QUERY, region="bahrain", nocache=True):
        run.frames.append((name, _as_sent(payload)))


def _compare(monkeypatch, kind="rest", provider=None, *, cap=30.0, verdict=None, pictures=None):
    """One comparison; `verdict` and `pictures` are the waits inside those two steps."""
    run = Run(provider or Provider())
    ANTH.default = run.provider
    _install(monkeypatch, run, verdict, pictures)
    monkeypatch.setattr(scs, "STREAM_HARD_CAP_SECONDS", cap)

    async def _go():
        started = time.monotonic()
        task = asyncio.ensure_future(_rest(run) if kind == "rest" else _stream(run))
        await asyncio.wait([task], timeout=20.0)
        run.seconds = time.monotonic() - started
        assert task.done(), "the comparison ends"
        await task
        await asyncio.sleep(0.05)  # the audit row is written beside the answer

    asyncio.run(_go())
    return run


async def _never(*_args):
    await asyncio.Event().wait()


def _after(seconds):
    async def _wait(_service):
        await asyncio.sleep(seconds)
    return _wait


def _before_the_deadline(seconds):
    """The verdict arrives this many seconds before the data deadline of the comparison."""
    async def _wait(service):
        left = service._compare_deadline - seconds - time.monotonic()
        while left > 0:
            await asyncio.sleep(min(left, 0.5))
            left = service._compare_deadline - seconds - time.monotonic()
    return _wait


# ---------------------------------------------------------------------------
# state, switches and shared expectations
# ---------------------------------------------------------------------------
def _reset_modules():
    lr._reset_router_state()
    budget._reset_openai_egress_stop_state()


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, redis_fake):
    """No switch or knob of the machine reaches a row; the modules start and end in their first state."""
    for name in list(os.environ):
        if name.startswith(MACHINE_PREFIXES):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(css, "_service", None)
    _reset_modules()
    yield
    _reset_modules()


def _ready(monkeypatch, consent):
    """The provider is configured and the switch is on."""
    s06._knobs(monkeypatch)
    consent.set(3)
    monkeypatch.setenv(SWITCH, "true")


def _control(monkeypatch, consent, kind="rest"):
    """The comparison a row is measured against; then the switch is on."""
    _ready(monkeypatch, consent)
    monkeypatch.delenv(SWITCH)
    run = _compare(monkeypatch, kind)
    assert run.result.get("success") is True
    assert _found(run.result, VW + RW) == list(VW + RW)
    assert all(p["price"]["amount"] and p["image_url"] for p in run.result["overview"]["products"])
    monkeypatch.setenv(SWITCH, "true")
    return run


def _ask(provider=None):
    """moderate_output for a short text: (allowed, reason, answered)."""
    async def _go():
        lr.bind_request_scope()
        return await css.get_content_safety_service().moderate_output("Two phones of last year")

    if provider is not None:
        ANTH.default = provider
    outcome = asyncio.run(_go())
    return outcome.allowed, outcome.reason, getattr(outcome, "answered", None)


def _in_turn(*names):
    """The provider's answers, one per call."""
    return [lambda _request, name=name: _answer(name) for name in names]


def _data(body):
    """The winner, the scores, the prices, the ratings, the pictures and the specs of a result."""
    return {
        "winner": [body["winner_index"], body["overview"]["winner"]["product_index"]],
        "scores": body["scoring"]["scores"],
        "products": [[p["name"], p["price"], p["rating"], p["image_url"]] for p in body["overview"]["products"]],
        "specs": [p["specs"] for p in body["specs"]["products"]],
    }


def _check_without_write_up(body, control):
    """A complete result without the write-up: the data and the winner of the control, the review text kept."""
    assert body.get("success") is True
    assert (body.get("comparison") or {}).get("error") == es.COMPARISON_GENERATION_ERROR
    assert not body["metadata"].get("partial")
    assert _found(body, VW) == []
    assert _found(body, RW) == list(RW)
    assert _data(body) == _data(control.result)


def _plain(payload):
    """A payload without its clock and date fields; numbers rounded to six digits."""
    if isinstance(payload, dict):
        return {name: _plain(value) for name, value in payload.items() if name not in CLOCK_FIELDS}
    if isinstance(payload, (list, tuple)):
        return [_plain(value) for value in payload]
    return round(payload, 6) if isinstance(payload, float) else payload


def _digest(payload):
    return hashlib.sha256(json.dumps(_plain(payload), sort_keys=True).encode("ascii")).hexdigest()


# ===========================================================================
# R01-R05: the answer of moderate_output
# ===========================================================================
CAUSES = {"refusal": "refusal", "http_529": "unavailable", "http_401": "unavailable", "http_429": "unavailable",
          "bad_json": "malformed", "flagged_text": "malformed", "paused": "unavailable", "spend_cap": "unavailable"}


@pytest.mark.parametrize("cause", list(CAUSES))
def test_r01_no_answer(monkeypatch, consent, cause):
    """The provider declines, fails, is paused, meets the spend cap or sends a malformed reply: not allowed,
    the reason of the cause, marked as no answer."""
    _ready(monkeypatch, consent)
    if cause == "paused":
        s06._cache_in_time(monkeypatch)
        monkeypatch.setattr(budget, "_redis_get", lambda *_args, **_kwargs: s06._open_state(5))
    if cause == "spend_cap":
        s06.SpendRec(monkeypatch, refuse=True)
    assert _ask(Provider(names=cause)) == (False, CAUSES[cause], False)


@pytest.mark.parametrize("reply", ["uncertain", "uncertain_flagged"], ids=["flagged_false", "flagged_true"])
def test_r02_undecided(monkeypatch, consent, reply):
    """The model says it cannot decide and no second model is on: not allowed, malformed, marked as no answer."""
    _ready(monkeypatch, consent)
    assert _ask(Provider(names=reply)) == (False, "malformed", False)


def test_r03_stray_error(monkeypatch, consent):
    """moderate_with_claude raises a LookupError: not allowed, unavailable, marked as no answer."""
    def _raise(*_args, **_kwargs):  # the first thing moderate_with_claude asks for is its model
        raise LookupError("no such model")

    _ready(monkeypatch, consent)
    monkeypatch.setattr(lr._model_config, "anthropic_model", _raise)
    assert _ask() == (False, "unavailable", False)


@pytest.mark.parametrize("knob, replies", [("0.3", ("hang",)), ("1.5", ("uncertain_slow", "hang"))],
                         ids=["first_model", "second_model"])
def test_r04_time_is_over(monkeypatch, consent, knob, replies):
    """A short time knob and a first or a second model that needs 3 seconds: timeout, marked as no answer, in under
    2.2 seconds in all; no failure is counted on the provider."""
    _ready(monkeypatch, consent)
    monkeypatch.setenv(SECOND_MODEL, "true")
    assert _ask(Provider())[:2] == (True, None)
    ANTH.reset()
    monkeypatch.setenv(TIME_KNOB, knob)
    failures = []
    monkeypatch.setattr(budget, "record_failure", failures.append)
    ANTH.script = _in_turn(*replies)
    started = time.monotonic()
    outcome = _ask()
    seconds = time.monotonic() - started
    assert outcome == (False, "timeout", False)
    assert seconds < 2.2
    assert [call["model"] for call in ANTH.calls] == [s06.HAIKU, s06.SONNET][:len(replies)]
    assert failures == []


@pytest.mark.parametrize("value, seconds", [
    (None, 4.5), ("", 4.5), ("x", 4.5), ("inf", 4.5), ("nan", 4.5), ("0", 4.5), ("-1", 4.5), ("2.5", 2.5),
], ids=["unset", "empty", "text", "inf", "nan", "zero", "negative", "number"])
def test_r05_time_knob(monkeypatch, value, seconds):
    """The time knob: a positive number is taken, anything else gives 4.5 seconds."""
    s06._set_flag(monkeypatch, TIME_KNOB, value)
    read = getattr(lr, "moderation_timeout", None)
    assert callable(read), "llm_router.moderation_timeout() gives the seconds of one check"
    assert read() == seconds


# ===========================================================================
# R06-R13: the comparison (REST)
# ===========================================================================
def test_r06_rest_two_texts(monkeypatch, consent):
    """All clear: the provider reads exactly two texts, the write-up with both names and the review text."""
    _control(monkeypatch, consent)
    run = _compare(monkeypatch)
    assert sorted(item.about for item in run.provider.asked) == ["reviews", "write_up"]
    write_up, reviews = run.provider.about("write_up")[0].text, run.provider.about("reviews")[0].text
    assert _found(write_up, VW + NAMES + RW) == list(VW + NAMES)
    assert _found(reviews, VW + RW) == list(RW)


@pytest.mark.parametrize("cause", ["refusal", "http_529", "bad_json", "uncertain", "hang"])
def test_r07_rest_no_answer(monkeypatch, consent, caplog, cause):
    """The write-up gets no answer: the result arrives without it, with the review text, the data and the winner;
    one constant log line, no audit row, and no log record holds a word of the two texts."""
    control = _control(monkeypatch, consent)
    if cause == "hang":
        monkeypatch.setenv(TIME_KNOB, "1.0")
    caplog.set_level(logging.INFO)
    caplog.clear()
    run = _compare(monkeypatch, provider=Provider(write_up=cause))
    _check_without_write_up(run.result, control)
    lines = [record.getMessage() for record in caplog.records]
    assert len([line for line in lines if "[TEXT_CHECK] no answer reason=" in line]) == 1
    assert _found(caplog.text, VW + RW) == []
    assert run.audit_rows == []


@pytest.mark.parametrize("answer", ["flagged", "refusal"], ids=["flagged", "no_answer"])
def test_r08_rest_review_text(monkeypatch, consent, caplog, answer):
    """The review text is flagged or gets no answer: the result has the write-up and no review text; no refusal,
    no audit row; the stored review objects keep their three fields."""
    _control(monkeypatch, consent)
    caplog.set_level(logging.INFO)
    caplog.clear()
    run = _compare(monkeypatch, provider=Provider(reviews=answer))
    assert run.result.get("success") is True
    assert _found(caplog.text, VW + RW) == []
    assert _found(run.result, RW) == []
    assert _found(run.result, VW) == list(VW)
    assert run.audit_rows == []
    assert all(REVIEW_FIELDS <= set(stored) for stored in run.reviews.values())
    assert _found(run.reviews, RW) == list(RW)


def test_r09_rest_no_answer_for_both(monkeypatch, consent):
    """Neither text gets an answer: the result arrives without both."""
    control = _control(monkeypatch, consent)
    run = _compare(monkeypatch, provider=Provider(write_up="refusal", reviews="http_529"))
    assert run.result.get("success") is True
    assert _found(run.result, VW + RW) == []
    assert _data(run.result) == _data(control.result)


def test_r10_rest_review_text_beside_the_verdict(monkeypatch, consent):
    """The verdict step takes 1 second: the review text is asked about before the verdict is there."""
    _control(monkeypatch, consent)
    run = _compare(monkeypatch, verdict=_after(1.0))
    asked = run.provider.about("reviews")
    assert len(asked) == 1
    assert run.verdict_at - asked[0].at > 0.5


def test_r11_rest_late_verdict(monkeypatch, consent):
    """Cap 4 seconds, the verdict arrives 0.4 seconds before the data deadline and each answer takes 0.8 seconds:
    the complete result, in under 6.5 seconds."""
    _control(monkeypatch, consent)
    run = _compare(monkeypatch, provider=Provider(write_up="slow", reviews="slow"), cap=4.0,
                   verdict=_before_the_deadline(0.4))
    assert run.result.get("success") is True
    assert not run.result["metadata"].get("partial")
    assert _found(run.result, VW + RW) == list(VW + RW)
    assert run.seconds < 6.5


def test_r12_rest_late_verdict_no_answer(monkeypatch, consent):
    """Cap 4 seconds, time knob 1.0, the verdict arrives 0.6 seconds before the cap and the write-up gets no
    answer in time: the complete result without the write-up; no word of it is kept for a cut-off result."""
    control = _control(monkeypatch, consent)
    monkeypatch.setenv(TIME_KNOB, "1.0")
    run = _compare(monkeypatch, provider=Provider(write_up="hang"), cap=4.0, verdict=_before_the_deadline(0.6))
    _check_without_write_up(run.result, control)
    assert _found(run.service._partial_comparison, VW) == []


def test_r13_rest_cut_off_result(monkeypatch, consent):
    """Cap 2 seconds, the verdict never arrives and the review text has no answer yet: the cut-off result holds
    no review text."""
    _control(monkeypatch, consent)
    monkeypatch.setenv(TIME_KNOB, "9")
    run = _compare(monkeypatch, provider=Provider(reviews="never"), cap=2.0, verdict=_never)
    assert run.result.get("success") is True
    assert run.result["metadata"].get("partial") is True
    assert _found(run.result, RW) == []


# ===========================================================================
# R14-R18: the comparison (stream)
# ===========================================================================
def test_r14_stream_frames_so_far(monkeypatch, consent):
    """When the write-up is asked about, the frames sent so far hold no word of the two texts."""
    _control(monkeypatch, consent, "stream")
    run = _compare(monkeypatch, "stream")
    asked = run.provider.about("write_up")
    assert len(asked) == 1
    assert _found(asked[0].frames, VW + RW) == []


def test_r15_stream_all_clear(monkeypatch, consent):
    """All clear: two texts read, the frames in their usual order, a neutral `reviews` frame, and the write-up in
    `verdict` and `complete`."""
    control = _control(monkeypatch, consent, "stream")
    run = _compare(monkeypatch, "stream")
    assert sorted(item.about for item in run.provider.asked) == ["reviews", "write_up"]
    assert [name for name, _payload in run.frames] == [name for name, _payload in control.frames]
    frames, usual = dict(run.frames), dict(control.frames)
    assert [p["review_summary"] for p in frames["reviews"]["products"]] == [NEUTRAL_SUMMARY, NEUTRAL_SUMMARY]
    assert _found(frames["reviews"], RW) == []
    assert _found(frames["verdict"], VW) == _found(usual["verdict"], VW) != []
    assert _found(frames["complete"], VW + RW) == list(VW + RW)


def test_r16_stream_no_answer(monkeypatch, consent):
    """The write-up gets no answer: no frame holds a word of it; `complete` is the result without the write-up."""
    control = _control(monkeypatch, consent, "stream")
    run = _compare(monkeypatch, "stream", Provider(write_up="refusal"))
    assert _found(run.frames, VW) == []
    assert run.frames[-1][0] == "complete"
    _check_without_write_up(run.result, control)


def test_r17_stream_flagged(monkeypatch, consent):
    """The write-up is flagged: no frame holds a word of it; the last two frames are the refusal; one audit row."""
    _control(monkeypatch, consent, "stream")
    run = _compare(monkeypatch, "stream", Provider(write_up="flagged"))
    assert _found(run.frames, VW) == []
    assert run.frames[-2:] == [("settle_complete", REFUSAL), ("complete", REFUSAL)]
    assert [event for event, _details in run.audit_rows] == ["content_blocked"]


def test_r18_stream_deadline(monkeypatch, consent):
    """The stream deadline is on with a cap of 2 seconds and the write-up never gets an answer: the stream ends by
    the deadline; `complete` is the result without the write-up."""
    control = _control(monkeypatch, consent, "stream")
    monkeypatch.setenv(STREAM_DEADLINE, "true")
    run = _compare(monkeypatch, "stream", Provider(write_up="never"), cap=2.0)
    assert _found(run.frames, VW) == []
    _check_without_write_up(run.result, control)
    assert run.seconds < 3.7


# ===========================================================================
# P01-P10: recorded results and existing answers
# ===========================================================================
@pytest.mark.parametrize("kind", ["rest", "stream"])
@pytest.mark.parametrize("value", [None, "", "false", "0"], ids=["unset", "empty", "false", "zero"])
def test_p01_switch_off(monkeypatch, consent, value, kind):
    """The switch off, every other switch on: the recorded steps and the recorded result."""
    _ready(monkeypatch, consent)
    for name in OTHER_SWITCHES:
        monkeypatch.setenv(name, "true")
    s06._set_flag(monkeypatch, SWITCH, value)
    steps = []
    build, moderate = scs.build_comparison_response, css.ContentSafetyService.moderate_output

    def _build(**kwargs):
        steps.append("built")
        return build(**kwargs)

    async def _moderate(self, text):
        steps.append(text)
        return await moderate(self, text)

    monkeypatch.setattr(scs, "build_comparison_response", _build)
    monkeypatch.setattr(css.ContentSafetyService, "moderate_output", _moderate)
    run = _compare(monkeypatch, kind)
    assert steps == ["built", PLAIN_TEXT]
    assert run.provider.asked == []
    assert _digest(run.body if kind == "rest" else run.frames) == PLAIN_DIGESTS[kind]


def test_p03_rest_flagged_refusal(monkeypatch, consent, caplog):
    """The write-up is flagged: the refusal and one audit row with the keyed code of the query."""
    _ready(monkeypatch, consent)
    monkeypatch.setenv("DEVICE_KEY_PEPPER", "synthetic")
    caplog.set_level(logging.INFO)
    run = _compare(monkeypatch, provider=Provider(write_up="flagged"))
    assert run.result == REFUSAL
    assert _found(caplog.text, VW + RW) == []
    digest = typed_text_code(QUERY)
    assert digest and len(digest) == 64
    assert run.audit_rows == [("content_blocked", {"query_hash": digest, "layer": "moderation_api"})]


def test_p04_rest_all_clear(monkeypatch, consent, caplog):
    """All clear: the result equals the control, and no log record holds a word of the texts."""
    control = _control(monkeypatch, consent)
    caplog.set_level(logging.INFO)
    caplog.clear()
    run = _compare(monkeypatch)
    assert run.provider.about("write_up") != []
    assert _plain(run.result) == _plain(control.result)
    assert _found(caplog.text, VW + RW) == []


def test_p05_cut_off_after_a_clear_answer(monkeypatch, consent):
    """All clear, then the wait for the pictures never ends, cap 2 seconds: the cut-off result keeps the write-up."""
    _ready(monkeypatch, consent)
    run = _compare(monkeypatch, cap=2.0, pictures=_never)
    assert run.result.get("success") is True
    assert run.result["metadata"].get("partial") is True
    assert _found(run.result, VW) == list(VW)


def test_p06_second_model_clears(monkeypatch, consent):
    """The first model cannot decide, the second model is on and clears the text: allowed."""
    _ready(monkeypatch, consent)
    monkeypatch.setenv(SECOND_MODEL, "true")
    ANTH.script = _in_turn("uncertain", "clear")
    assert _ask()[:2] == (True, None)
    assert [call["model"] for call in ANTH.calls] == [s06.HAIKU, s06.SONNET]


def test_p07_word_filter(monkeypatch, consent):
    """The switch on: the word filter gives its usual answer for a query, for a text and for a list of offers."""
    _ready(monkeypatch, consent)
    safety = css.get_content_safety_service()
    query = safety.check_query_intent("handgun holster review")
    assert (query.allowed, query.reason, query.blocklist_match) == (False, "weapons", "handgun")
    assert safety.is_text_safe("a switchblade with a wooden grip") is False
    offers = [{"title": "handgun holster", "snippet": ""}, {"title": "iPhone 15 case", "snippet": "clear"}]
    assert safety.filter_shopping_items(offers) == [offers[1]]
    assert ANTH.calls == []


def test_p08_photo_names_flagged(monkeypatch, consent):
    """Photo entry, the names on the photo are flagged: the usual body."""
    from fastapi.testclient import TestClient

    from app.api import image_routes
    from app.main import app

    async def _identify(_images):
        return {"products": [{"brand": "Apple", "name": "iPhone 15"}, {"brand": "Samsung", "name": "Galaxy S24"}],
                "cost": 0.003}

    async def _audit(*_args, **_kwargs):
        return None

    _ready(monkeypatch, consent)
    monkeypatch.setattr(image_routes, "identify_products", _identify)
    monkeypatch.setattr(audit_service, "log_audit_event", _audit)
    ANTH.default = Provider(names="flagged")
    files = [("images", (name, s06.JPEG_BYTES, "image/jpeg")) for name in ("a.jpg", "b.jpg")]
    response = TestClient(app, raise_server_exceptions=False).post("/api/v1/image/identify", files=files)
    assert response.status_code == 200
    assert response.json() == {
        "success": False, "action": "need_second_product", "products": [],
        "message": "Sharper match coming up " + chr(0x2014) + " try a clearer photo or a different product.",
        "vision_cost": 0.003, "code": "CONTENT_UNAVAILABLE", "layer": "vision_moderation"}
    assert len(ANTH.calls) == 1


def test_p09_read_for_each_comparison(monkeypatch, consent):
    """The switch is read for each comparison, not once per process."""
    _ready(monkeypatch, consent)
    asked = []
    for value in ("true", None, "true"):
        s06._set_flag(monkeypatch, SWITCH, value)
        asked.append(len(_compare(monkeypatch).provider.asked))
    assert asked == [2, 0, 2]


def test_p10_cut_off_with_clear_reviews(monkeypatch, consent):
    """Cap 2 seconds, the verdict never arrives and the review text is clear: the cut-off result keeps it."""
    _ready(monkeypatch, consent)
    run = _compare(monkeypatch, cap=2.0, verdict=_never)
    assert run.result.get("success") is True
    assert run.result["metadata"].get("partial") is True
    assert _found(run.result, RW) == list(RW)


# ===========================================================================
# G01-G14: one end for both checks, the refusal, the parts of a text, one service object used twice
# ===========================================================================
def _check_without_both_texts(body, control):
    """A complete result without the write-up and the review text: the data and the winner of the control."""
    assert body.get("success") is True
    assert not body["metadata"].get("partial")
    assert (body.get("comparison") or {}).get("error") == es.COMPARISON_GENERATION_ERROR
    assert _found(body, VW + RW) == []
    assert _data(body) == _data(control.result)


def _data_before_the_deadline(monkeypatch, seconds):
    """The data of the two products is ready this many seconds before the data deadline of the comparison."""
    fetch, wait = scs.StructuredComparisonService._fetch_product_data, _before_the_deadline(seconds)

    async def _fetch(self, *args, **kwargs):
        data = await fetch(self, *args, **kwargs)
        await wait(self)
        return data

    monkeypatch.setattr(scs.StructuredComparisonService, "_fetch_product_data", _fetch)


def _steps(monkeypatch):
    """What the comparisons do from here on, in order: "built" for a result, the text of a moderate_output call."""
    steps = []
    build, moderate = scs.build_comparison_response, css.ContentSafetyService.moderate_output

    def _build(**kwargs):
        steps.append("built")
        return build(**kwargs)

    async def _moderate(self, text):
        steps.append(text)
        return await moderate(self, text)

    monkeypatch.setattr(scs, "build_comparison_response", _build)
    monkeypatch.setattr(css.ContentSafetyService, "moderate_output", _moderate)
    return steps


def test_g01_stream_deadline_for_both(monkeypatch, consent):
    """The stream deadline is on with a cap of 2 seconds and neither text ever gets an answer: the stream ends by the
    deadline; `complete` is the complete result without both texts."""
    control = _control(monkeypatch, consent, "stream")
    monkeypatch.setenv(STREAM_DEADLINE, "true")
    run = _compare(monkeypatch, "stream", Provider(write_up="never", reviews="never"), cap=2.0)
    _check_without_both_texts(run.result, control)
    assert _found(run.frames, VW + RW) == []
    assert run.seconds < 3.7


def test_g02_rest_late_data_no_answer(monkeypatch, consent):
    """Cap 4 seconds, the data is ready 0.8 seconds before the data deadline and neither text ever gets an answer:
    the complete result without both texts."""
    control = _control(monkeypatch, consent)
    _data_before_the_deadline(monkeypatch, 0.8)
    run = _compare(monkeypatch, provider=Provider(write_up="never", reviews="never"), cap=4.0)
    _check_without_both_texts(run.result, control)


def test_g03_rest_late_data_write_up_clear(monkeypatch, consent):
    """Cap 4 seconds, the data is ready 0.4 seconds before the data deadline, the write-up is clear after 0.8 seconds
    and the review text never gets an answer: the complete result with the write-up and without the review text."""
    control = _control(monkeypatch, consent)
    _data_before_the_deadline(monkeypatch, 0.4)
    run = _compare(monkeypatch, provider=Provider(write_up="slow", reviews="never"), cap=4.0)
    assert run.result.get("success") is True
    assert not run.result["metadata"].get("partial")
    assert _found(run.result, VW + RW) == list(VW)
    assert _data(run.result) == _data(control.result)


def test_g04_one_service_object_twice(monkeypatch, consent):
    """One service object used twice: the second run is as with a fresh object."""
    _ready(monkeypatch, consent)
    service = scs.StructuredComparisonService()
    monkeypatch.setattr(scs, "StructuredComparisonService", lambda: service)
    steps = _steps(monkeypatch)
    _compare(monkeypatch)
    assert [step == "built" for step in steps] == [False, False, True]
    steps.clear()
    monkeypatch.delenv(SWITCH)
    _compare(monkeypatch)
    assert steps == ["built", PLAIN_TEXT]


def test_g05_refusal_before_the_pictures(monkeypatch, consent):
    """The write-up is flagged and the wait for the pictures never ends: the refusal, in under 2.5 seconds."""
    _ready(monkeypatch, consent)
    run = _compare(monkeypatch, provider=Provider(write_up="flagged"), cap=3.0, pictures=_never)
    assert run.result == REFUSAL
    assert run.seconds < 2.5


def test_g06_data_deadline(monkeypatch, consent):
    """The switch on, cap 4 seconds: when the verdict step starts, the data deadline is the cap after the start of the
    comparison, not later (0.3 seconds of slack)."""
    left = []

    async def _look(service):
        left.append(service._compare_deadline - time.monotonic())

    _ready(monkeypatch, consent)
    run = _compare(monkeypatch, cap=4.0, verdict=_look)
    assert run.provider.about("write_up") != []
    assert len(left) == 1 and left[0] < 4.3


def test_g07_verdict_step_first(monkeypatch, consent):
    """The verdict step takes 1 second: it is under way before the review text is asked about."""
    started = []

    async def _wait(_service):
        started.append(time.monotonic())
        await asyncio.sleep(1.0)

    _ready(monkeypatch, consent)
    run = _compare(monkeypatch, verdict=_wait)
    asked = run.provider.about("reviews")
    assert (len(started), len(asked)) == (1, 1)
    assert asked[0].at - started[0] > 0.15


def test_g08_no_time_left(monkeypatch, consent):
    """Half a second is left for a check: no answer, and nothing is sent."""
    _ready(monkeypatch, consent)
    check = getattr(css.get_content_safety_service(), "check_text", None)
    assert callable(check)
    outcome = asyncio.run(check("Two phones of last year", 0.5))
    assert (outcome.allowed, outcome.reason, outcome.answered) == (False, "no_time", False)
    assert ANTH.calls == []


def test_g09_verdict_with_an_error_field(monkeypatch, consent):
    """A verdict that carries its own `error` field is read like any other: flagged, the refusal."""
    plain = _write_up
    monkeypatch.setitem(globals(), "_write_up", lambda winner: {**plain(winner), "error": "a vwdeclared note"})
    _ready(monkeypatch, consent)
    assert _compare(monkeypatch, provider=Provider(write_up="flagged")).result == REFUSAL


def test_g10_stream_verdict_after_the_cap(monkeypatch, consent):
    """The stream deadline is off and the verdict arrives after the cap of 2 seconds: the complete result."""
    _ready(monkeypatch, consent)
    run = _compare(monkeypatch, "stream", cap=2.0, verdict=_after(2.4))
    assert _found(run.result, VW + RW) == list(VW + RW)


def test_g11_refusal_before_the_review_answer(monkeypatch, consent):
    """The write-up is flagged and the review text never gets an answer: the refusal in under 2.5 seconds."""
    _ready(monkeypatch, consent)
    run = _compare(monkeypatch, provider=Provider(write_up="flagged", reviews="never"))
    assert run.result == REFUSAL
    assert run.seconds < 2.5


def test_g12_long_sentences(monkeypatch, consent):
    """A long sentence is read to its end."""
    plain = _write_up
    monkeypatch.setitem(globals(), "_write_up", lambda winner: {
        **plain(winner), "winner_reason": "Its " + "very " * 300 + "vwreason screen"})
    _ready(monkeypatch, consent)
    run = _compare(monkeypatch)
    assert _found(run.provider.about("write_up")[0].text, VW) == list(VW)


@pytest.mark.parametrize("kind", ["rest", "stream"])
def test_g13_page_quotes(monkeypatch, consent, kind):
    """The page quotes that come with a review text stay with a clear answer and are left out with it."""
    plain = _review
    monkeypatch.setitem(globals(), "_review", lambda slot: {
        **plain(slot), "retailer_quotes": [{"quote": "A pagequote about the battery", "source": "Shop A"}]})
    _ready(monkeypatch, consent)
    assert "pagequote" in json.dumps(_compare(monkeypatch, kind).result)
    run = _compare(monkeypatch, kind, Provider(reviews="flagged"))
    assert run.result.get("success") is True
    assert "pagequote" not in json.dumps([run.body, run.frames])


def test_g14_diagnostic_line(monkeypatch, consent):
    """The diagnostic line of the verdict step holds the length of a text."""
    _ready(monkeypatch, consent)
    shown = getattr(es, "_diag_text", None)
    assert callable(shown)
    assert shown("A vwdeclared phone") == "18 characters"
    assert "_diag_text(" in inspect.getsource(es.generate_comparison)
