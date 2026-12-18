"""IMPORT-1 step 1b: one module per category (scripts/kb_import_categories.py), rows of spec 5.1.

RED rows here: r06 (the ids equal the reader's), r07 (OWN_READER_MECHANISMS equals the walker's
readers), r08 (the guard order equals the walker's _guards), r09 (the size reading), r61 (the
registry, the closed module and the price range). CONTROL row here: k02 (the walker's readers as at
base; it guards r07's premise).

Step 2: r06 now holds the public variant_key(record, product_key) equal to the walker for a
record built for every row of its table, and _variant_id(product_key, size_ml) to the old
values; r09 reads SizeReading(value, unit) and keeps the step-1 pair (ml, grams). New RED
rows: r19 (a size reading holds a value and a unit together, or neither) and r20 (the
not-retail pack lists are the module's).

The walker (scripts/cron_feed_walker.py) is imported READ ONLY: no row sets, calls into or changes
anything of it beyond _ml, _conc, _guards and a HostWalk over an invented row. The new modules are
reached through ``_mod()`` (find_spec + an assertion), so every RED row fails at base on an
AssertionError inside its body.

Every host is invented under example.test; brands and titles are invented ("Testhouse Alpha",
"Slate Meadow"). No row opens a socket; the switches of the environment are cleared per row.
Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import dataclasses
import importlib
import importlib.util
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

CATS = "scripts.kb_import_categories"
REC = "scripts.kb_import_record"
JUDGE = "scripts.kb_import_judge"
WALKER = "scripts.cron_feed_walker"
NOW = datetime(2026, 11, 2, 6, 0, tzinfo=timezone.utc)
HOST = "alpha.example.test"
URL = "https://alpha.example.test/p/slate-meadow"


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _mod(name):
    assert _present(name), "%s does not exist (IMPORT-1 not built)" % name
    return importlib.import_module(name)


def _attr(mod, name):
    assert hasattr(mod, name), "%s.%s is missing (IMPORT-1 not built)" % (mod.__name__, name)
    return getattr(mod, name)


def _clear_switches(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _record(rec, title="Slate Meadow Eau de Parfum 100ml", brand="Testhouse Alpha", size_value="100",
            size_unit="ml", category_text=None, attributes=None, option_text=None):
    obj = {
        "version": 1,
        "collector": {"name": "col_one", "run_id": "run-1"},
        "source": {"host": HOST, "url": URL},
        "collection": {"observed_at": _iso(NOW - timedelta(hours=1))},
        "permission": {},
        "product": {"title_text": title, "brand_text": brand, "category_text": category_text},
        "identifiers": {},
        "variant": {"size_value": size_value, "size_unit": size_unit, "option_text": option_text},
        "attributes": attributes if attributes is not None else {},
        "offer": {"amount": "25.500", "currency": "BHD"},
    }
    res = rec.parse_line(json.dumps(obj).encode("utf-8"), 1, NOW)
    assert res.record is not None, "the crafted record parses (refusal %s)" % res.refusal
    return res.record


def _perfume(cats):
    module = _attr(cats, "PerfumeModule")()
    assert module.name == "perfume" and module.live is True
    return module


# ---------------------------------------------------------------------------
# r06: the ids equal the reader's
# ---------------------------------------------------------------------------


def test_import1_r06_ids_equal_the_readers(monkeypatch):
    _clear_switches(monkeypatch)
    cats = _mod(CATS)
    rec = _mod(REC)
    walker = importlib.import_module(WALKER)
    common = importlib.import_module("scripts.kb_seed_common")
    kb = common.kb_leaf()
    module = _perfume(cats)
    for value in (0, 1, 100, 250, 5000, 5001, 6000, -3, "100", 100.0, None, True, False):
        assert _attr(cats, "_ml")(value) == walker._ml(value), "_ml of an invented value"
    pairs = (
        ("Testhouse Alpha", "Slate Meadow Eau de Parfum 100ml"),
        ("  Testhouse Gamma ", "Quiet Harbour Eau de Toilette"),
        ("Testhouse Delta", "Paper Lantern Extrait de Parfum 50ml"),
        ("Testhouse Epsilon", "Paper Lantern"),
    )
    for i, (brand, title) in enumerate(pairs):
        r = _record(rec, title=title, brand=brand)
        pid = module.product_key(r)
        assert pid == kb.kb_product_id(brand.strip(), title), "product key of pair %d" % i
        if i == 0:
            assert pid is not None, "the first pair has a key"
        if pid is None:
            continue
        assert _attr(cats, "_conc")(pid) == walker._conc(pid), "_conc of pair %d" % i
        _attr(cats.PerfumeModule, "_variant_id")
        for ml in (None, 0, 1, 100, 5000, 5001, 6000):
            want = kb.kb_variant_key(pid, walker._conc(pid), walker._ml(ml))
            assert module._variant_id(pid, ml) == want, "variant id of pair %d" % i
            # the public form takes the record: a record of that size for every row of the table
            sized = _record(rec, title=title, brand=brand, size_value=None if ml is None else str(ml),
                            size_unit=None if ml is None else "ml")
            assert module.product_key(sized) == pid, "the sized record's key, pair %d" % i
            assert module.variant_key(sized, pid) == want, "variant key of pair %d, %r ml" % (i, ml)
    assert module.product_key(_record(rec, brand=None)) is None, "no brand, no key"


# ---------------------------------------------------------------------------
# r07 and k02: the readers
# ---------------------------------------------------------------------------


def test_import1_r07_own_reader_mechanisms_equal_the_walkers():
    judge = _mod(JUDGE)
    walker = importlib.import_module(WALKER)
    got = tuple(_attr(judge, "OWN_READER_MECHANISMS"))
    assert got == tuple(walker.READERS) + tuple(walker.EXTRA_READERS), "OWN_READER_MECHANISMS"
    assert got == ("shopify", "woo_store_json", "salla_pages", "zid")


def test_import1_k02_walker_readers_as_at_base():
    walker = importlib.import_module(WALKER)
    assert tuple(walker.READERS) == ("shopify", "woo_store_json"), "READERS"
    assert list(walker.EXTRA_READERS) == ["salla_pages", "zid"], "EXTRA_READERS keys"


# ---------------------------------------------------------------------------
# r08: the guard order equals _guards
# ---------------------------------------------------------------------------


def test_import1_r08_guard_order_equals_the_walkers(monkeypatch):
    _clear_switches(monkeypatch)
    cats = _mod(CATS)
    rec = _mod(REC)
    walker = importlib.import_module(WALKER)
    module = _perfume(cats)
    titles = (
        "Slate Meadow Eau de Parfum 100ml",
        "Quiet Harbour Garden Lamp",
        "Slate Meadow Eau de Parfum Replica",
        "Slate Meadow Eau de Parfum Travel Case",
        "Slate Meadow Eau de Parfum Replica Case",
        "Quiet Harbour Garden Lamp Case",
    )
    keys = set()
    for i, title in enumerate(titles):
        walk = walker.HostWalk({"host": HOST}, {})
        ok = walker._guards(walk, title, title)
        want = None if ok else next(iter(walk.counts))
        got = module.guard(_record(rec, title=title))
        assert got == want, "guard of title %d" % i
        keys.add(want)
    assert keys == {None, "non_fragrance", "counterfeit", "accessory"}, "every guard is met"


# ---------------------------------------------------------------------------
# r09: the size reading
# ---------------------------------------------------------------------------


def test_import1_r09_size_reading(monkeypatch):
    _clear_switches(monkeypatch)
    cats = _mod(CATS)
    rec = _mod(REC)
    ps = importlib.import_module("app.services.price_service")
    module = _perfume(cats)
    reading = _attr(cats, "SizeReading")
    table = (
        ("100", "ml", reading(Decimal("100"), "ml"), (100, None)),
        ("3.4", "oz", reading(Decimal(ps.extract_size_ml_any("3.4 oz")), "ml"),
         (ps.extract_size_ml_any("3.4 oz"), None)),
        ("7.5", "ml", reading(None, None), (None, None)),
        ("100", "g", reading(Decimal("100"), "g"), (None, Decimal("100"))),
        ("2", "pcs", reading(None, None), (None, None)),
        (None, None, reading(None, None), (None, None)),
        ("100", None, reading(None, None), (None, None)),
    )
    for value, unit, want, pair in table:
        got = module.size(_record(rec, size_value=value, size_unit=unit))
        assert got == want, "size of %r %r" % (value, unit)
        assert (got.ml, got.grams) == pair, "the step-1 pair (ml, grams) of %r %r" % (value, unit)
    assert ps.extract_size_ml_any("3.4 oz") == 100, "the size reader's oz answer"


# ---------------------------------------------------------------------------
# r61: the registry, the closed module and the price range
# ---------------------------------------------------------------------------


def test_import1_r61_registry_and_closed_module(monkeypatch):
    _clear_switches(monkeypatch)
    cats = _mod(CATS)
    rec = _mod(REC)
    registry = _attr(cats, "REGISTRY")
    assert list(registry) == ["perfume", "makeup", "skincare"], "REGISTRY names"
    assert tuple(_attr(cats, "LIVE")) == ("perfume",), "LIVE"
    assert registry["perfume"].attribute_list == ("concentration_text", "gender_text", "inspired")
    assert registry["makeup"].attribute_list == ("shade_code", "finish_text", "form_text")
    assert registry["skincare"].attribute_list == ("skin_type_text", "form_text", "spf")
    reading = _attr(cats, "SizeReading")
    r = _record(rec)
    for name in ("makeup", "skincare"):
        m = registry[name]
        assert isinstance(m, _attr(cats, "NotLiveModule")) and m.live is False and m.name == name
        assert m.signal(r) is False and m.is_accessory(r) is False and m.is_copy(r) is False
        assert m.product_key(r) is None and m.pack(r) is None and m.size(r) == reading(None, None)
        assert m.price_ok(Decimal("10"), "BHD") is False
    reg = _attr(cats, "CategoryRegistry")(registry)
    assert reg.category_of(r) == "perfume"
    assert reg.category_of(_record(rec, attributes={"makeup": {"shade_code": "S1"}})) == "makeup"
    assert reg.category_of(_record(rec, attributes={"widgets": {"note": "x"}})) == "widgets"
    assert reg.category_of(_record(rec, title="Quiet Harbour Garden Lamp")) == "unknown"
    module = registry["perfume"]
    assert module.price_ok(Decimal("0"), "BHD") is False
    assert module.price_ok(Decimal("0.001"), "BHD") is True
    assert module.price_ok(Decimal(10) ** 11 - 1, "BHD") is True
    assert module.price_ok(Decimal(10) ** 11, "BHD") is False
    assert module.is_copy(_record(rec, attributes={"perfume": {"inspired": True}})) is True
    assert module.is_copy(_record(rec, title="Slate Meadow Eau de Parfum Replica")) is True
    assert module.is_copy(r) is False
    assert module.signal(_record(rec, title="Slate Meadow", category_text="Perfume")) is True


# ---------------------------------------------------------------------------
# r19: a size reading holds a value and a unit together, or neither
# ---------------------------------------------------------------------------


def test_import1_r19_size_reading_value_and_unit():
    cats = _mod(CATS)
    reading = _attr(cats, "SizeReading")
    assert tuple(f.name for f in dataclasses.fields(reading)) == ("value", "unit"), "SizeReading fields"
    assert reading.__dataclass_params__.frozen, "SizeReading is frozen"
    for value, unit in ((Decimal("1"), None), (None, "ml"), (None, "g")):
        raised = False
        try:
            reading(value, unit)
        except ValueError:
            raised = True
        assert raised, "a half reading raises ValueError (%r, %r)" % (value, unit)
    table = (
        (Decimal("100"), "ml", 100, None),
        (Decimal("100.0"), "ml", 100, None),
        (Decimal("7.5"), "ml", None, None),
        (Decimal("100"), "g", None, Decimal("100")),
        (Decimal("2"), "pcs", None, None),
        (Decimal("3.4"), "oz", None, None),
        (None, None, None, None),
    )
    for value, unit, ml, grams in table:
        got = reading(value, unit)
        assert (got.value, got.unit) == (value, unit), "the reading keeps %r %r" % (value, unit)
        assert got.ml == ml and type(got.ml) is type(ml), "ml of %r %r" % (value, unit)
        assert got.grams == grams, "grams of %r %r" % (value, unit)


# ---------------------------------------------------------------------------
# r20: the not-retail pack lists are the module's
# ---------------------------------------------------------------------------


def test_import1_r20_not_retail_lists_per_module():
    cats = _mod(CATS)
    judge = _mod(JUDGE)
    base = _attr(cats, "CategoryModule")
    perfume = _attr(cats, "PerfumeModule")
    record_list = tuple(_attr(perfume, "record_not_retail"))
    assert record_list == ("tester", "gift_set", "refill", "sample", "decant"), "perfume's record list"
    module_list = tuple(_attr(perfume, "module_not_retail"))
    assert module_list == ("tester", "decant_sample", "set", "refill", "body"), "perfume's module list"
    assert module_list == tuple(_attr(cats, "COPY_PACKS")), "perfume's module list is COPY_PACKS"
    base_list = tuple(_attr(base, "record_not_retail"))
    assert base_list == ("tester", "gift_set", "sample", "decant"), "the base record list"
    assert "refill" not in base_list, "a refill is its own variant in a new category"
    assert tuple(_attr(base, "module_not_retail")) == (), "the base module list"
    registry = _attr(cats, "REGISTRY")
    for name in ("makeup", "skincare"):
        m = registry[name]
        assert tuple(m.record_not_retail) == base_list and tuple(m.module_not_retail) == (), name
    for name in ("NOT_RETAIL_PACKS", "MODULE_NOT_RETAIL"):
        assert not hasattr(judge, name), "the judge's own %s is deleted" % name
