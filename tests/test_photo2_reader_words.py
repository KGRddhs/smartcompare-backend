"""PHOTO-2: the words the photo reader writes where it read nothing are not used.

Where it read no house or no name the reader writes "Unknown" and "Unknown Product".
ENABLE_CAMERA_READER_WORDS off (the default): the route counts, compares and names them as if
they were read. On: an item without a name is left out, an item without a house keeps its name
and has the house "". The list of the words is the result gate's.

RED rows fail before the change on an assertion; CONTROL rows pass before and after it.
No network, no model: the reader, the text check and the comparison are stand-ins. The names
are invented. The file is plain ASCII.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as app_main  # noqa: F401  (first: it loads the environment file)
from app.api import image_routes
from app.api.auth_routes import get_optional_user
from app.main import app
from app.middleware.rate_limiter import limiter
from app.services import content_safety_service, openai_service, result_gate
from tests import test_retro_w2_1 as rw

SWITCH = "ENABLE_CAMERA_READER_WORDS"
GATE = "ENABLE_RESULT_GATE"
READER_V2 = "ENABLE_VISION_IDENTITY_V2"
METER = "ENABLE_PAID_ROUTE_METERING"
ON = ("true", "1", "yes", "on", " TRUE ")
OFF = (None, "", "false", "0", "off", "no", "maybe")
CLEARED = (
    SWITCH,
    GATE,
    READER_V2,
    "DEVICE_KEY_PEPPER",
    "ENABLE_ANON_USAGE_GATE",
    "ENABLE_ANTHROPIC_CRITIC",
    "ENABLE_ANTHROPIC_MODERATION",
    "ENABLE_ANTHROPIC_TEXT",
    "ENABLE_ANTHROPIC_VERDICT",
    "ENABLE_ANTHROPIC_VISION",
    "ENABLE_CAMERA_FAILURE_ENVELOPE",
    "ENABLE_COMPARE_AUTH_REQUIRED",
    "ENABLE_DEVICE_DAILY_QUOTA",
    "ENABLE_FRAGRANCE_ONLY_GATE",
    "ENABLE_LLM_LEDGER_V2",
    "ENABLE_OPENAI_PRE_V3",
    "ENABLE_REQUEST_CONTEXT_HEADERS",
    "ENABLE_RESULT_STATUS_METADATA",
    "ENABLE_SEARCH_LOG_TRUTH",
    "ENABLE_SONNET_ESCALATION",
)
USER = {
    "id": "photo2-user",
    "email": "photo2@example.test",
    "access_token": "photo2-synthetic",
}
MADE_UP_HOUSE = "Unknown"
MADE_UP_NAME = "Unknown Product"
NO_PRODUCT = {
    "success": False,
    "action": "error",
    "error": "No products could be identified in the image(s). Try a clearer photo.",
    "vision_cost": 0.003,
}
TAKE_ANOTHER = "Take another photo or type a product to compare with."


def _item(brand, name, size=None, **more):
    return {
        "brand": brand,
        "name": name,
        "size_or_count": size,
        "visible_price": None,
        "confidence": "high",
        **more,
    }


READ = _item("Veskora", "Alder Noir", "100ml")
READ_2 = _item("Solune", "Rosewood Veil", "50ml")
NO_HOUSE = _item(MADE_UP_HOUSE, "Alder Noir", "100ml")
NO_HOUSE_2 = _item(MADE_UP_HOUSE, "Rosewood Veil", "50ml")
NO_NAME = _item("Veskora", MADE_UP_NAME)
NO_NAME_BUT_A_SIZE = _item("Veskora", MADE_UP_NAME, "100ml")
NOTHING_READ = _item(MADE_UP_HOUSE, MADE_UP_NAME)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in CLEARED:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(METER, "true")
    prior, saved = limiter.enabled, dict(app.dependency_overrides)
    limiter.enabled = False
    app.dependency_overrides[get_optional_user] = lambda: dict(USER)
    try:
        yield
    finally:
        limiter.enabled = prior
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved)


class _Run:
    """One request: its answer and everything the route handed on."""

    def __init__(self, monkeypatch, vision, switch=None, *more):
        self.compared, self.checked, self.logged, self.saved = [], [], [], []
        self.ledger = rw.Ledger()
        for name in (SWITCH,) + tuple(more):
            monkeypatch.setenv(name, "true")
        if switch is None:
            monkeypatch.delenv(SWITCH, raising=False)
        else:
            monkeypatch.setenv(SWITCH, switch)
        rw._stub_camera(
            monkeypatch,
            self.ledger,
            vision={"products": copy.deepcopy(vision), "cost": 0.003},
        )
        run = self

        class _Service:
            async def compare_from_text(self, query, **kw):
                run.compared.append((query, copy.deepcopy(kw.get("vision_products"))))
                return copy.deepcopy(rw.DELIVERED)

        class _Check:
            async def moderate_vision_output(self, vision_result):
                run.checked.append(copy.deepcopy(vision_result["products"]))
                return content_safety_service.SafetyResult(allowed=True)

        def _log(**kw):
            run.logged.append((kw.get("query"), kw.get("products_found")))
            return rw._done()

        def _save(**kw):
            run.saved.append((kw.get("query"), copy.deepcopy(kw.get("full_response"))))
            return rw._done()

        async def _no_preferences(_user_id):
            return None

        monkeypatch.setattr(image_routes, "StructuredComparisonService", _Service)
        monkeypatch.setattr(
            content_safety_service, "get_content_safety_service", lambda: _Check()
        )
        monkeypatch.setattr(image_routes, "log_search", _log)
        monkeypatch.setattr(image_routes, "save_comparison_and_track_cohort", _save)
        monkeypatch.setattr(image_routes, "_camera_user_preferences", _no_preferences)
        answer = rw._post_identify(TestClient(app, raise_server_exceptions=False))
        self.status, self.body = answer.status_code, answer.json()

    def refunds(self):
        assert self.ledger.refunds in ([], [USER["id"]]), self.ledger.refunds
        return [
            label for label in self.ledger.labels if label.startswith("usage_refund.")
        ]


def _one_product(run, brand, name, size="100ml"):
    """The answer for one read item: its name, a refund, no comparison."""
    text = (brand + " " + name + " " + size).strip()
    assert run.status == 200 and run.compared == [], (run.body, run.compared)
    assert run.refunds() == ["usage_refund.image.need_second_product"]
    assert run.body == {
        "success": True,
        "action": "need_second_product",
        "products": [_item(brand, name + " " + size, size)],
        "message": "Identified: " + text + ". " + TAKE_ANOTHER,
        "vision_cost": 0.003,
    }


# ---------------------------------------------------------------------------
# off
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", OFF, ids=repr)
def test_off_the_words_are_used_as_before(monkeypatch, value):
    """CONTROL: the pair is compared with the word as its house."""
    run = _Run(monkeypatch, [NO_HOUSE, READ_2], value)
    query = "Unknown Alder Noir 100ml vs Solune Rosewood Veil 50ml"
    assert run.compared == [
        (
            query,
            [
                _item(MADE_UP_HOUSE, "Alder Noir 100ml", "100ml"),
                _item("Solune", "Rosewood Veil 50ml", "50ml"),
            ],
        )
    ]
    assert (
        run.status == 200 and run.body["action"] == "comparison" and run.refunds() == []
    )
    assert (
        [entry[0] for entry in run.logged]
        == [query]
        == [entry[0] for entry in run.saved]
    )


def test_off_an_item_without_a_name_is_compared_as_before(monkeypatch):
    """CONTROL."""
    run = _Run(monkeypatch, [READ, NO_NAME])
    assert [query for query, _items in run.compared] == [
        "Veskora Alder Noir 100ml vs Veskora Unknown Product"
    ]


def test_off_every_blank_of_the_reader_stays(monkeypatch):
    """CONTROL: the texts are put together as before, also with outer blanks."""
    one = _Run(monkeypatch, [_item(" Veskora", "Alder Noir ")])
    assert one.body["message"] == "Identified:  Veskora Alder Noir . " + TAKE_ANOTHER
    pair = _Run(monkeypatch, [_item(" Veskora", "Alder Noir "), READ_2])
    query = " Veskora Alder Noir  vs Solune Rosewood Veil 50ml"
    assert pair.compared[0][0] == query
    assert pair.logged == [
        (query, [" Veskora Alder Noir ", "Solune Rosewood Veil 50ml"])
    ]


# ---------------------------------------------------------------------------
# on
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", ON, ids=repr)
def test_on_every_spelling(monkeypatch, value):
    """RED: two items without a house: one comparison of the two names."""
    run = _Run(monkeypatch, [NO_HOUSE, NO_HOUSE_2], value)
    assert run.compared == [
        (
            "Alder Noir 100ml vs Rosewood Veil 50ml",
            [
                _item("", "Alder Noir 100ml", "100ml"),
                _item("", "Rosewood Veil 50ml", "50ml"),
            ],
        )
    ]
    assert run.body["action"] == "comparison" and run.refunds() == []


@pytest.mark.parametrize(
    "item",
    [NO_NAME, NO_NAME_BUT_A_SIZE, NOTHING_READ],
    ids=["house_only", "house_and_size", "nothing"],
)
def test_on_one_item_without_a_name_is_no_product(monkeypatch, item):
    """RED: a size alone is no name."""
    run = _Run(monkeypatch, [item], "true")
    assert (run.status, run.body, run.compared) == (200, NO_PRODUCT, [])
    assert run.refunds() == ["usage_refund.image.zero_products"]


def test_on_one_item_without_a_house(monkeypatch):
    """RED: its name alone is shown, without a word that was not read."""
    _one_product(_Run(monkeypatch, [NO_HOUSE], "true"), "", "Alder Noir")


@pytest.mark.parametrize("gate", [(), (GATE,)], ids=["gate_off", "gate_on"])
@pytest.mark.parametrize(
    "pair", [[READ, NO_NAME], [NO_NAME, READ]], ids=["second", "first"]
)
def test_on_the_read_half_of_a_pair_is_kept(monkeypatch, pair, gate):
    """RED: one item was read: the answer asks for the other one, also with the result gate
    on, which refused the whole photo."""
    _one_product(_Run(monkeypatch, pair, "true", *gate), "Veskora", "Alder Noir")


def test_off_the_result_gate_answers_such_a_pair_as_before(monkeypatch):
    """CONTROL."""
    run = _Run(monkeypatch, [READ, NO_NAME], None, GATE)
    assert run.body["reason"] == "placeholder_identity" and run.compared == []


@pytest.mark.parametrize("gate", [(), (GATE,)], ids=["gate_off", "gate_on"])
def test_on_a_pair_without_names_is_no_product(monkeypatch, gate):
    """RED."""
    run = _Run(monkeypatch, [NO_NAME, NOTHING_READ], "true", *gate)
    assert (run.status, run.body, run.compared) == (200, NO_PRODUCT, [])
    assert run.refunds() == ["usage_refund.image.zero_products"]


@pytest.mark.parametrize("gate", [(), (GATE,)], ids=["gate_off", "gate_on"])
def test_on_a_later_read_item_takes_the_place(monkeypatch, gate):
    """RED: three items, the first without a name: the other two are compared, and they are
    the two that the result gate looks at."""
    run = _Run(monkeypatch, [NO_NAME, READ, READ_2], "true", *gate)
    assert [query for query, _items in run.compared] == [
        "Veskora Alder Noir 100ml vs Solune Rosewood Veil 50ml"
    ]
    assert len(run.compared[0][1]) == 2


@pytest.mark.parametrize("gate", [(), (GATE,)], ids=["gate_off", "gate_on"])
@pytest.mark.parametrize("vision", [[READ], [READ, READ_2]], ids=["one", "pair"])
def test_on_read_items_are_as_before(monkeypatch, vision, gate):
    """CONTROL: the same answer, comparison, check, log row and history row."""
    seen = []
    for value in (None, "true"):
        run = _Run(monkeypatch, vision, value, *gate)
        seen.append(
            (run.status, run.body, run.compared, run.checked, run.logged, run.saved)
        )
    assert seen[0] == seen[1]


@pytest.mark.parametrize("size", [100, 3.4, True, ["100ml"]], ids=repr)
def test_on_a_size_that_is_no_text_counts_as_not_read(monkeypatch, size):
    """RED: the same answer as for a missing size."""
    odd = _Run(monkeypatch, [_item("Veskora", "Alder Noir", size), READ_2], "true")
    none = _Run(monkeypatch, [_item("Veskora", "Alder Noir"), READ_2], "true")
    assert (odd.status, odd.body, odd.compared) == (200, none.body, none.compared)
    assert odd.compared[0][0] == "Veskora Alder Noir vs Solune Rosewood Veil 50ml"


def test_on_outer_blanks_go_from_the_texts_only(monkeypatch):
    """RED: the message and the query are stripped; the products keep what was read."""
    odd = _item(" Veskora", "Alder Noir ")
    one = _Run(monkeypatch, [odd], "true")
    assert one.body["message"] == "Identified: Veskora Alder Noir. " + TAKE_ANOTHER
    pair = _Run(monkeypatch, [odd, READ_2], "true")
    ((query, items),) = pair.compared
    assert query == "Veskora Alder Noir vs Solune Rosewood Veil 50ml"
    assert (items[0]["brand"], items[0]["name"]) == (" Veskora", "Alder Noir ")


def test_on_the_text_check_reads_what_the_reader_gave(monkeypatch):
    """RED on its second half: the check runs before the words are taken out."""
    run = _Run(monkeypatch, [NO_HOUSE, NO_NAME], "true")
    assert run.checked == [[NO_HOUSE, NO_NAME]]
    assert run.body["products"] == [_item("", "Alder Noir 100ml", "100ml")]


def test_on_no_row_of_the_log_or_the_history_holds_the_words(monkeypatch):
    """RED."""
    run = _Run(monkeypatch, [NO_HOUSE, READ_2, NO_NAME], "true")
    query = "Alder Noir 100ml vs Solune Rosewood Veil 50ml"
    assert run.logged == [(query, ["Alder Noir 100ml", "Solune Rosewood Veil 50ml"])]
    assert [entry[0] for entry in run.saved] == [query]
    assert "unknown" not in repr(run.saved + run.logged).lower()


# ---------------------------------------------------------------------------
# the second reader
# ---------------------------------------------------------------------------


def _second_reader(*items):
    """What the second reader hands on for these answers of the model, one photo each."""
    raw = [
        {**item, "image_index": i, "is_product": True} for i, item in enumerate(items)
    ]
    kept, _counts = openai_service._normalize_vision_products_v2(raw, len(raw))
    return openai_service._select_vision_products_v2(kept, len(raw))


def test_the_second_reader_writes_the_same_words():
    """CONTROL: why its answers are the main case here."""
    kept = _second_reader(
        {"brand": None, "name": "Alder Noir"}, {"brand": "Veskora", "name": " "}
    )
    assert [(p["brand"], p["name"]) for p in kept] == [
        (MADE_UP_HOUSE, "Alder Noir"),
        ("Veskora", MADE_UP_NAME),
    ]


def test_on_with_the_second_reader(monkeypatch):
    """RED: its inner keys reach the comparison and no answer."""
    model = {
        "product_type": "eau de parfum",
        "category": "fragrance",
        "confidence": "high",
    }
    pair = _second_reader(
        {"brand": None, "name": "Alder Noir", **model},
        {"brand": "Solune", "name": "Rosewood Veil", **model},
    )
    run = _Run(monkeypatch, pair, "true", READER_V2)
    ((query, items),) = run.compared
    assert query == "Alder Noir vs Solune Rosewood Veil"
    assert items == [{**pair[0], "brand": ""}, pair[1]]
    assert (
        items[0]["_product_type"] == "eau de parfum" and items[1]["_image_index"] == 1
    )
    shown = run.body["metadata"]["identified_products"]
    assert [p["brand"] for p in shown] == ["", "Solune"]
    assert not [key for p in shown for key in p if key.startswith("_")]


# ---------------------------------------------------------------------------
# which words
# ---------------------------------------------------------------------------

CYRILLIC = "".join(chr(code) for code in (0x0417, 0x043E, 0x0440, 0x044F))
CHINESE = chr(0x9999) + chr(0x6C34)
ARABIC = "".join(chr(code) for code in (0x0639, 0x0637, 0x0631))


@pytest.mark.parametrize(
    "word",
    sorted(result_gate.PLACEHOLDERS)
    + ["UNKNOWN", " Unknown  Product ", "N/A", None, 212],
    ids=repr,
)
def test_on_the_words_of_the_result_gate(monkeypatch, word):
    """RED: as a name the item is left out, as a house it is empty."""
    assert _Run(monkeypatch, [_item("Veskora", word)], "true").body == NO_PRODUCT
    _one_product(
        _Run(monkeypatch, [_item(word, "Alder Noir", "100ml")], "true"),
        "",
        "Alder Noir",
    )


@pytest.mark.parametrize(
    "name",
    ["Unknown Pleasure", "Product No 5", "N", CYRILLIC, CHINESE, ARABIC],
    ids=ascii,
)
def test_on_any_other_name_is_read(monkeypatch, name):
    """CONTROL: a longer name with such a word in it, one letter, another script."""
    _one_product(
        _Run(monkeypatch, [_item("Veskora", name, "100ml")], "true"), "Veskora", name
    )


# ---------------------------------------------------------------------------
# the switch
# ---------------------------------------------------------------------------


def test_the_switch_is_read_once_in_a_request(monkeypatch):
    """RED."""
    seen = []
    real = os.getenv

    def _spy(name, *args, **kwargs):
        seen.append(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(os, "getenv", _spy)
    _Run(monkeypatch, [READ, READ_2], "true")
    assert seen.count(SWITCH) == 1


def test_only_the_photo_route_names_the_switch():
    """RED."""
    root = Path(app_main.__file__).resolve().parent
    named = [p for p in root.rglob("*.py") if SWITCH in p.read_text(encoding="utf-8")]
    assert [p.name for p in named] == ["image_routes.py"]
