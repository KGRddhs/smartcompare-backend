"""CK2b part one: rows r01 to r22, c01 and c02 of SPEC_CK2b section 5 (the pure store key).

Every row imports app.services.kb_parse INSIDE the test through _kp() (CK2a's LW1): a missing module is
an AssertionError naming it, so this file collects at the base and every RED row fails there on its own;
c01 and c02 hold at the base. Fixtures are invented ("Testhouse", "Testoil Works", "Testline", "Ember
Nine", "Quiet Harbour", "Lantern"); the alias rows build their brands from the module's own frozen table;
R1b's pairs and the golden titles are read from their files and never printed: a failure names a row, a
pair id, an index or a field. An assert that touches a word of the module's alias table or copy-word
exception, R1b's switch sets or a Parsed of a file's side asserts a precomputed boolean, so the runner
prints none of their values. No value of a switch is typed here: r03 reads R1b's named switch sets from
its test file, r19 sets an invented variable. Every row first removes each ENABLE_* variable (_clean).
"""
import ast
import dataclasses
import importlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = "app.services.kb_parse"
MODULE_REL = "app/services/kb_parse.py"
SCRIPT_REL = "scripts/kb_parse_dry_run.py"
R1B = ROOT / "tests" / "data" / "r1b_invented_pairs.json"
R1B_TEST = ROOT / "tests" / "test_r1b_matching_pairs.py"
GOLDEN = ROOT / "tests" / "data" / "golden_identity_r1a.json"
EN_DASH = "\U00002013"
ARABIC = "\U00000639\U00000637\U00000631"  # three Arabic letters
PROBE_VAR = "CK2B_R19_INVENTED_SWITCH"     # r19: an invented variable, never a switch of the product
TH = "Testhouse"                           # invented brand

# invented titles of the rows below (r08 reads every one of them)
R02_PAIRS = (("Quiet Harbour Pour Homme EDT", "Quiet Harbour Pour Femme EDT"),
             ("Quiet Harbour for Him EDT", "Quiet Harbour for Her EDT"),
             ("Quiet Harbour (M) EDT", "Quiet Harbour (F) EDT"),
             ("Quiet Harbour Men EDT", "Quiet Harbour Women EDT"))
R02_PLAIN, R02_FOR_MEN = "Quiet Harbour EDT", "Quiet Harbour for Men EDT"
R02_ARABIC = (ARABIC + " for men", ARABIC + " for women")
R06 = ("Harbour Oud by Testhouse Oud", "Ember Nine by Testhouse", "Testhouse Ember Nine")
R07 = ("Ember Nine EDP", "\U0000ff25\U0000ff4d\U0000ff42\U0000ff45\U0000ff52 Nine EDP", "Quel\U000000dfan EDT",
       "Quelssan EDT")
R08 = ("Ember Nine Eau de Parfum Intense", "Ember Nine Parfum Intense")
R09_WORDS = ("Elixir", "Intense", "Absolu", "Extreme")
R09 = tuple("Ember Nine %s EDP" % w for w in R09_WORDS) + ("Ember Nine Le Parfum", "Ember Nine Elixir Parfum")
R10 = ("Ember Nine EDT", "Ember Nine")
R11 = ("Ember Nine EDP 7.5ml", "Ember Nine EDP 50ml / 100ml", "Ember Nine EDP p100ml", "Ember Nine EDP 3.4 oz",
       "Ember Nine EDP 100ml")
R12 = ("7 PM Lantern", "7PM Lantern", "Q", "Harbour IX", "Lantern No.3", "Lantern No 3", "Ember Nine by Night")
R13 = ("Ember Harbour EDT", "Harbour Ember EDT")
R14_TESTER = "Ember Nine EDP Tester"
R14_AUDIENCE = ("Testhouse Pour Homme EDT Tester", "Testhouse Pour Homme EDT")  # a name of audience words only
R14_ROLL = ("Ember Nine Oil Roll-On", "Ember Nine Oil Roll On", "Ember Nine Oil Rollon")
R15_MARKED = ("Testhouse Ember Nine EDP" + EN_DASH + " by Testoil Works (Oil 12)",
              "Ember Nine EDP" + EN_DASH + " by Testoil Works (Oil 12)")
R15_ENTITY = "Ember Nine EDP &#8211; by Testoil Works"
R15_WORDS = "Ember Nine EDP inspired by Testline"
R15_OWN = "Ember Nine EDP" + EN_DASH + " by Testhouse"
R15_DOUBT = "Ember Nine by Night EDP by Testhouse"
R15_COPY_TEXT = "Ember Nine EDP" + EN_DASH + " by Testoil Works"
R16_SAMPLE = "Ember Nine EDP Sample"
R16_LONG = "Ember " + "Nine " * 120 + "EDP"
R17_BRANDS = ("Unknown", "N/A", "Product", "This Product", "Unknown Brand")
R17_TITLE = "Unknown Product"
R18_WITH = "Ember\U0000200eNine\U0000200f Harbour\U0000061c EDP\U00000600"
R18_WITHOUT = "EmberNine Harbour EDP"
R21 = ("Testhouse Ember Nine EDP", "Ember Nine EDP by Testhouse", "Ember Nine EDP")
R21_OUD = ("Oud Ember by Testhouse Oud", "Ember by Testhouse Oud")
R22_FULL = "Ember Nine EDP" + EN_DASH + " by Testhouse Perfumes"
TITLES = (sum(R02_PAIRS, ()) + (R02_PLAIN, R02_FOR_MEN) + R06 + R07 + R08 + R09 + R10 + R11 + R12 + R13
          + (R14_TESTER,) + R14_AUDIENCE + R14_ROLL + R15_MARKED
          + (R15_ENTITY, R15_WORDS, R15_OWN, R15_DOUBT, R15_COPY_TEXT)
          + (R16_SAMPLE, R16_LONG, R17_TITLE, R18_WITHOUT) + R21 + R21_OUD + (R22_FULL,))

#: r19: the ruled table of spec 3.2 (raw value, mode)
R19 = ((None, "off"), ("", "off"), ("false", "off"), ("0", "off"), ("no", "off"), ("off", "off"),
       ("dry", "off"), ("DRY", "off"), ("true", "dry"), ("1", "dry"), ("yes", "dry"), ("on", "dry"),
       (" apply ", "apply"), ("APPLY", "apply"), ("applied", "off"), ("garbage", "off"))
#: r04 and c02: the text rules of spec 3.2 and the fences of 2.8
SCRIPT_NAMES = ("kb_seed_common", "seed_kb_batch", "seed_kb_brands_wikidata", "cron_feed_walker", "cron_pdp_discovery")
TEXT_WORDS = SCRIPT_NAMES + (
    "kb_service", "fet" + "cher", "request_context", "legacy_hash", "device_lookup_keys", "search_normalizer",
    "category_gate", "robots_registry", "salla_pages", "shopify_reader_only", "kb_merge_log", "kb_before_values",
    "kb_product_redirects", "://", "www.", chr(64), "qaren" + "bot", "named" + "_agent", "gpt" + "-",
    "claude" + "-", "gemini", "getenv", "environ")
R04_IMPORTS = {"__future__", "dataclasses", "re", "typing", "unicodedata", "app.services.kb_text_clean"}
R04_NAMES = {"os", "getenv", "environ", "putenv", "__import__", "logging", "logger", "open", "print", "exec",
             "eval", "time", "datetime"}


def _kp():
    """The module, imported inside the row (LW1): a missing module is an AssertionError naming it;
    every other error goes through."""
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, "app/services/kb_parse.py is missing (CK2b not built)"
    return importlib.import_module(MODULE)


def _clean(monkeypatch):
    """Every ENABLE_* variable removed for this row (monkeypatch restores them after it)."""
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _repo_bytes(rel):
    """A repository file's bytes; CRLF folded to LF only on a Windows checkout."""
    data = (ROOT / rel).read_bytes()
    return data.replace(b"\r\n", b"\n") if os.name == "nt" else data


def _key(kp, brand, title, **kw):
    return kp.store_product_key(kp.parse_listing(brand, title, **kw))


def _core(kp, brand, title, **kw):
    return "-".join(kp.parse_listing(brand, title, **kw).name_core)


def _r1b_sides(pid):
    """The two (brand, title) sides of one R1b pair, read from its file."""
    data = json.loads(R1B.read_text(encoding="utf-8"))
    for pair in data["pairs"]:
        if pair["id"] == pid:
            return (pair["a"]["brand"], pair["a"]["title"]), (pair["b"]["brand"], pair["b"]["title"])
    raise AssertionError("R1b holds no pair %s" % pid)


def _golden_sides():
    """(brand, title) of every golden typed name and title (the title side: the vendor, else the house)."""
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    out = []
    for entry in data["entries"]:
        house = entry["identity"]["house"]
        out.append((house, entry["typed"]))
        for title in entry.get("titles") or []:
            out.append((title.get("vendor") or house, title["text"]))
    return out


def _r1b_switch_sets():
    """R1b's named switch sets (SWITCH_SETS of its test file), read by AST: never typed here."""
    tree = ast.parse(R1B_TEST.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "SWITCH_SETS"
                                                for t in node.targets):
            return ast.literal_eval(node.value)
    return ()


def _keeps_marks(value):
    """r18: a stand-in for the cleaner's key_text that folds case and keeps every format character."""
    return value.casefold() if isinstance(value, str) else ""


def _raises(value):
    """r20: a stand-in for the cleaner's key_text that always fails."""
    raise RuntimeError("r20 stand-in")


# ---------------------------------------------------------------------------
# RED rows (each fails at the base on _kp()'s AssertionError)
# ---------------------------------------------------------------------------

def test_ck2b_r01_r1b_i06_men_and_women_two_keys(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    a, b = _r1b_sides("i-06")
    pa, pb = kp.parse_listing(*a), kp.parse_listing(*b)
    ka, kb = kp.store_product_key(pa), kp.store_product_key(pb)
    both = ka is not None and kb is not None
    assert both, "r01: a side of i-06 has no key"
    two = ka != kb
    assert two, "r01: i-06 gives one key"
    audiences = sorted([str(pa.audience), str(pb.audience)]) == ["men", "women"]
    assert audiences, "r01: i-06 audiences"


def test_ck2b_r02_audience_is_a_key_part(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    for i, (men, women) in enumerate(R02_PAIRS):
        km, kw = _key(kp, TH, men), _key(kp, TH, women)
        assert km is not None and kw is not None and km != kw, "r02: pair %d gives one key or none" % i
    plain, for_men = kp.parse_listing(TH, R02_PLAIN), kp.parse_listing(TH, R02_FOR_MEN)
    k_plain, k_men = kp.store_product_key(plain), kp.store_product_key(for_men)
    assert k_plain is not None and k_men is not None and k_plain != k_men, "r02: the one-sided pair gives one key"
    assert kp.store_key_prefix(plain) == kp.store_key_prefix(for_men), "r02: the one-sided pair's prefixes differ"
    assert plain.audience is None and k_plain.split("|")[4] == "-", "r02: an unstated audience is not '-'"
    assert "audience_unknown" in plain.review, "r02: no audience_unknown"
    for i, title in enumerate(R02_ARABIC):
        assert _key(kp, TH, title) is None, "r02: Arabic-script title %d has a key" % i


def test_ck2b_r03_no_switch_reaches_the_key(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    sets = _r1b_switch_sets()
    found = len(sets) == 4 and all(isinstance(s, dict) and s for s in sets)
    assert found, "r03: R1b's switch sets not found"
    sides = list(_r1b_sides("i-16")) + _golden_sides()

    def keys():
        return [kp.store_product_key(kp.parse_listing(brand, title)) for brand, title in sides]

    base = keys()
    one = base[0] is not None and base[0] == base[1]
    assert one, "r03: i-16 does not give one key"
    for i, switch_set in enumerate(sets):
        _clean(monkeypatch)
        for name, value in switch_set.items():
            monkeypatch.setenv(name, value)
        moved = [n for n, (x, y) in enumerate(zip(keys(), base)) if x != y]
        assert moved == [], "r03: under R1b's switch set %d the keys at indexes %s moved" % (i, moved)


def test_ck2b_r04_module_imports_and_text(monkeypatch):
    _kp()
    _clean(monkeypatch)
    raw = _repo_bytes(MODULE_REL)
    assert all(b < 128 for b in raw), "r04: a non-ASCII byte"
    assert b"\r" not in raw, "r04: a CR byte"
    text = raw.decode("ascii")
    low = text.lower()
    hits = [i for i, word in enumerate(TEXT_WORDS) if word in low]
    assert hits == [], "r04: words of spec 3.2's text rules at positions %s of TEXT_WORDS" % hits
    kb_names = sorted(set(re.findall(r"\bkb_[a-z0-9_]*", low)) - {"kb_text_clean"})
    assert kb_names == [], "r04: kb_ names other than the cleaner's: %s" % kb_names
    imports, names = set(), set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            imports.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module or "")
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
    assert imports <= R04_IMPORTS, "r04: imports outside spec 3.2: %s" % sorted(imports - R04_IMPORTS)
    bad = sorted(names & R04_NAMES)
    assert bad == [], "r04: names of a setting read, an I/O, a log or a clock: %s" % bad


def test_ck2b_r05_alias_houses_by_whole_spelling(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    table = kp.ALIAS_TABLE
    n_rows = len(table)
    assert n_rows == 13, "r05: the alias table holds %d rows, not 13" % n_rows
    shared = 0
    for row, (canonical, spellings) in enumerate(table):
        singles = {s[0] for s in spellings if len(s) == 1}
        for word in canonical.split("+"):
            if "&" in word or word in singles:
                continue
            for brand, own in ((TH + " " + word.title(), "testhouse"), (word.title() + " Testname", "testname")):
                p = kp.parse_listing(brand, "Ember Nine EDP")
                kept = p.ok and p.house_key == "+".join(sorted({own, word}))
                assert kept, "r05: row %d: a brand sharing one word took another house" % row
                shared += 1
    assert shared >= 24, "r05: too few one-word brands (%d)" % shared
    for row, (canonical, spellings) in enumerate(table):
        multi = [s for s in spellings if len(s) > 1]
        forms = [" ".join(w.title() for w in s) for s in spellings]
        forms += [s[0].upper() for s in spellings if len(s) == 1]
        forms += [" & ".join(w.title() for w in s) for s in multi]
        forms += ["&".join(w.title() for w in s) for s in multi]
        forms += [w.upper() for w in canonical.split("+") if "&" in w]
        forms += [s[0].upper() + " - " + " ".join(w.title() for w in multi[0]) for s in spellings if len(s) == 1 and multi]
        forms += [" ".join(w.title() for w in s).replace("o", "\U000000f4").replace("e", "\U000000e9")
                  for s in spellings]
        for n, form in enumerate(forms):
            same = kp.parse_listing(form, "Ember Nine EDP").house_key == canonical
            assert same, "r05: row %d: form %d does not give its canonical" % (row, n)


def test_ck2b_r06_house_phrases_removed_whole(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    assert _core(kp, "Testhouse Oud", R06[0]) == "harbour-oud", "r06: a house word in the name was removed"
    assert _core(kp, TH, R06[1]) == "ember-nine", "r06: 'by <house>' left in the core"
    assert _core(kp, TH, R06[2]) == "ember-nine", "r06: the leading house left in the core"


def test_ck2b_r07_entities_accents_and_compatibility_forms_fold(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    for pid in ("i-15", "i-16"):
        a, b = _r1b_sides(pid)
        ka, kb = _key(kp, *a), _key(kp, *b)
        one = ka is not None and ka == kb
        assert one, "r07: %s does not give one key" % pid
    plain = _key(kp, TH, R07[0])
    assert plain is not None and _key(kp, "Testh\U000000f4use", R07[0]) == plain, "r07: K3 does not fold the accent"
    assert _key(kp, TH, R07[1]) == plain, "r07: fullwidth letters do not fold"
    sharp = _key(kp, TH, R07[2])
    assert sharp is not None and sharp == _key(kp, TH, R07[3]), "r07: the sharp s does not fold"


def test_ck2b_r08_parfum_intense_never_a_concentration(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    p = kp.parse_listing(TH, R08[0])
    assert p.concentration == "EDP" and p.name_core == ("ember", "nine", "intense"), "r08: Eau de Parfum Intense"
    q = kp.parse_listing(TH, R08[1])
    assert q.concentration == "Parfum" and q.name_core == ("ember", "nine", "intense"), "r08: Parfum Intense"
    golden = [n for n, (brand, title) in enumerate(_golden_sides())
              if kp.parse_listing(brand, title).concentration == "Parfum Intense"]
    assert golden == [], "r08: golden sides %s give Parfum Intense" % golden
    invented = [n for n, title in enumerate(TITLES) if kp.parse_listing(TH, title).concentration == "Parfum Intense"]
    assert invented == [], "r08: invented titles %s give Parfum Intense" % invented


def test_ck2b_r09_name_words_and_le_parfum(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    for word, title in zip(R09_WORDS, R09):
        assert word.lower() in kp.parse_listing(TH, title).name_core, "r09: %s left the core" % word
    p = kp.parse_listing(TH, R09[4])
    assert "-".join(p.name_core) == "ember-nine-le-parfum" and p.concentration is None, "r09: Le Parfum"
    assert kp.store_product_key(p).split("|")[3] == "-", "r09: Le Parfum's key part is not '-'"
    q = kp.parse_listing(TH, R09[5])
    assert q.concentration == "Parfum" and "-".join(q.name_core) == "ember-nine-elixir", "r09: Elixir Parfum"


def test_ck2b_r10_concentration_never_from_the_brand(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    p = kp.parse_listing(TH, R10[0], "EDP")
    assert p.concentration is None and kp.store_product_key(p).split("|")[3] == "-", "r10: two labels keyed"
    assert "concentration_conflict" in p.review and p.concentration_source == "conflict", "r10: no conflict"
    q = kp.parse_listing("Testhouse Parfum", R10[1], "Eau de Parfum")
    assert q.concentration == "EDP" and q.concentration_source == "variant", "r10: the variant's label not used"
    r = kp.parse_listing("Testhouse Parfums", R10[1])
    assert r.concentration is None and kp.store_product_key(r).split("|")[3] == "-", "r10: read on the brand"


def test_ck2b_r11_sizes(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    a = kp.parse_listing(TH, R11[0])
    assert a.size_ml is None and "size_decimal" in a.review, "r11: 7.5ml"
    b = kp.parse_listing(TH, R11[1])
    assert b.size_ml is None and "size_many" in b.review, "r11: two sizes"
    assert kp.parse_listing(TH, R11[2]).size_ml == 100, "r11: p100ml"
    assert kp.parse_listing(TH, R11[3]).size_ml == 100, "r11: 3.4 oz"
    c = kp.parse_listing(TH, R11[4], variant_count=3)
    assert c.size_ml is None and c.name_core == ("ember", "nine"), "r11: the title's size read with three variants"


def test_ck2b_r12_short_words(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    k7 = _key(kp, TH, R12[0])
    assert k7 is not None and k7 == _key(kp, TH, R12[1]), "r12: '7 PM' and '7PM' differ"
    q = kp.parse_listing(TH, R12[2])
    assert q.ok and q.name_core == ("q",), "r12: a one-letter name is not kept"
    assert _core(kp, TH, R12[3]) == "harbour-ix", "r12: the roman numeral left the core"
    k3 = _key(kp, TH, R12[4])
    assert k3 is not None and k3 == _key(kp, TH, R12[5]), "r12: 'No.3' and 'No 3' differ"
    assert "by" not in kp.parse_listing(TH, R12[6]).name_core, "r12: a left-over 'by' stayed"


def test_ck2b_r13_word_order_kept(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    a, b = _key(kp, TH, R13[0]), _key(kp, TH, R13[1])
    assert a is not None and b is not None and a != b, "r13: the word order is lost"


def test_ck2b_r14_testers_r1b_pairs_and_roll_on(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    t = kp.parse_listing(TH, R14_TESTER)
    kt = kp.store_product_key(t)
    assert kt is not None and kt == _key(kp, TH, "Ember Nine EDP"), "r14: a tester is not the bottle's product"
    assert kp.store_variant_key(kt, t) is None and "pack_waits" in t.review, "r14: a tester's variant does not wait"
    at = kp.parse_listing(TH, R14_AUDIENCE[0])
    k_at = kp.store_product_key(at)
    bottle = k_at is not None and k_at == _key(kp, TH, R14_AUDIENCE[1])
    assert bottle, "r14: a tester named by its audience words is not the bottle's product"
    no_variant = kp.store_variant_key(k_at, at) is None
    assert no_variant, "r14: a tester named by its audience words keys a variant"
    a, b = _r1b_sides("i-08")
    ka, kb = _key(kp, *a), _key(kp, *b)
    one = ka is not None and ka == kb
    assert one, "r14: i-08 does not give one key"
    for pid in ("i-07", "i-09", "i-11", "i-20"):
        a, b = _r1b_sides(pid)
        ka, kb = _key(kp, *a), _key(kp, *b)
        two = ka is not None and kb is not None and ka != kb
        assert two, "r14: %s does not give two keys" % pid
    rolls = {_key(kp, TH, title) for title in R14_ROLL}
    assert len(rolls) == 1 and None not in rolls, "r14: the roll-on spellings differ"


def test_ck2b_r15_copies_way_c(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    for i, title in enumerate(R15_MARKED):
        p = kp.parse_listing(TH, title)
        assert p.copy_signal == "maker" and p.copy_maker == "testoil works", "r15: marked title %d" % i
        assert kp.store_product_key(p) is None and kp.store_variant_key("x", p) is None, "r15: a copy keyed (%d)" % i
        assert "copy_waits" in p.review, "r15: no copy_waits (%d)" % i
    assert kp.parse_listing(TH, R15_ENTITY).copy_signal == "maker", "r15: the escaped dash not read"
    assert kp.parse_listing(TH, R15_WORDS).copy_signal == "words", "r15: the copy words not read"
    exception = dict(kp.COPY_WORD_EXCEPTIONS)["replica"][0]
    for i, title in enumerate((R15_OWN, "Ember Nine Replica %s EDT" % exception.title())):
        p = kp.parse_listing(TH, title)
        plain = p.copy_signal is None and kp.store_product_key(p) is not None
        assert plain, "r15: unmarked title %d marked" % i
    d = kp.parse_listing(TH, R15_DOUBT)
    assert d.copy_signal is None and kp.store_product_key(d) is not None, "r15: the doubt title marked"
    assert "copy_doubt" in d.review, "r15: no copy_doubt"
    c = kp.parse_listing(TH, "Ember Nine EDP", copy_text=R15_COPY_TEXT)
    assert c.copy_signal == "maker" and kp.store_product_key(c) is None, "r15: copy_text alone does not mark"


def test_ck2b_r16_variant_key(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    p = kp.parse_listing(TH, "Ember Nine EDP")
    key = kp.store_product_key(p)
    assert key is not None, "r16: no product key"

    def vkey(size):
        return kp.store_variant_key(key, dataclasses.replace(p, size_ml=size))

    for size, part in ((100, "100"), (1, "1"), (5000, "5000"), (None, "-"), (0, "-"), (5001, "-")):
        assert vkey(size) == key + "|" + part, "r16: size %r" % (size,)
    for size in (-1, 7.5, True, "100"):
        assert vkey(size) is None, "r16: size %r keyed" % (size,)
    for size in (1, 100, 5000, None):
        assert 2 <= len(vkey(size)) - len(key) <= 5, "r16: length of size %r" % (size,)
    for i, title in enumerate((R14_TESTER, R16_SAMPLE)):
        q = kp.parse_listing(TH, title)
        assert kp.store_variant_key(kp.store_product_key(q), q) is None, "r16: pack %d keyed a variant" % i
    copy = kp.parse_listing(TH, R15_COPY_TEXT)
    assert kp.store_product_key(copy) is None and kp.store_variant_key(key, copy) is None, "r16: a copy keyed"
    long_ = kp.parse_listing(TH, R16_LONG)
    assert long_.ok and kp.store_product_key(long_) is None, "r16: a key over 512 characters"


def test_ck2b_r17_placeholders(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    for i, brand in enumerate(R17_BRANDS):
        p = kp.parse_listing(brand, "Ember Nine EDP")
        assert not p.ok and p.reason == "placeholder" and kp.store_product_key(p) is None, "r17: brand %d" % i
    sides = [kp.parse_listing(*s) for s in _r1b_sides("i-18")]
    none = [kp.store_product_key(p) is None for p in sides]
    assert any(none), "r17: i-18 keys both sides"
    assert all(p.reason == "placeholder" for p, n in zip(sides, none) if n), "r17: i-18's keyless side is no placeholder"
    t = kp.parse_listing(TH, R17_TITLE)
    assert t.reason == "placeholder" and kp.store_product_key(t) is None, "r17: the placeholder title keyed"


def test_ck2b_r18_arabic_letters_and_format_characters(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    for i, (brand, title) in enumerate(((TH + " " + ARABIC, "Ember Nine EDP"), (TH, ARABIC + " Nine EDP"))):
        p = kp.parse_listing(brand, title)
        assert not p.ok and p.reason == "non_latin_title", "r18: Arabic case %d" % i
    monkeypatch.setattr(kp, "key_text", _keeps_marks)
    a, b = _key(kp, TH, R18_WITH), _key(kp, TH, R18_WITHOUT)
    assert a is not None and a == b, "r18: format characters reach the key"


def test_ck2b_r19_key_mode_is_run_modes_table(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    common = importlib.import_module("scripts.kb_seed_common")
    for raw, mode in R19:
        assert kp.key_mode(raw) == mode, "r19: key_mode(%r)" % (raw,)
        if raw is None:
            monkeypatch.delenv(PROBE_VAR, raising=False)
        else:
            monkeypatch.setenv(PROBE_VAR, raw)
        assert common.run_mode(PROBE_VAR) == kp.key_mode(raw), "r19: run_mode differs for %r" % (raw,)


def test_ck2b_r20_never_raises_and_the_fault_reason(monkeypatch):
    kp = _kp()
    _clean(monkeypatch)
    junk = ((None, None), (1, 2), ([], {}), (TH, "x" * 10000), (TH, "Ember\U0000d800Nine"), (TH, "Ember\x00Nine"),
            (TH, "9" * 400 + "ml"))
    for brand, title in junk:
        for p in (kp.parse_listing(brand, title), kp.parse_listing(brand, title, 5, variant_count="3", copy_text=[1])):
            assert isinstance(p, kp.Parsed), "r20: not a Parsed"
            kp.store_product_key(p)
            kp.store_key_prefix(p)
            kp.store_variant_key(kp.store_product_key(p), p)
    assert not kp.parse_listing(None, None).ok and kp.parse_listing(1, 2).reason == "not_text", "r20: junk"
    monkeypatch.setattr(kp, "key_text", _raises)
    f = kp.parse_listing(TH, "Ember Nine EDP")
    assert f.ok is False and f.reason == "fault", "r20: a forced fault is not reason fault"
    assert kp.KEY_VERSION == "k2", "r20: KEY_VERSION"
    try:
        f.ok = True
    except dataclasses.FrozenInstanceError:
        pass
    else:
        raise AssertionError("r20: Parsed is not frozen")


def test_ck2b_r21_house_phrase_rule_q9(monkeypatch):
    """Ruling 108 (CK2b-F12 F2; it replaces the Q9 answer): the house's short run leaves the title at its
    start and after "by", so the three titles give one key; "Testhouse Oud" has no short run."""
    kp = _kp()
    _clean(monkeypatch)
    tp = [kp.parse_listing("Testhouse Perfumes", t) for t in R21]
    cores = ["-".join(p.name_core) for p in tp]
    assert cores == ["ember-nine", "ember-nine", "ember-nine"], "r21: Testhouse Perfumes cores"
    assert len({kp.store_product_key(p) for p in tp} - {None}) == 1, "r21: Testhouse Perfumes: not one key"
    th = [kp.parse_listing(TH, t) for t in R21]
    assert len({kp.store_product_key(p) for p in th}) == 1 and th[0].name_core == ("ember", "nine"), "r21: Testhouse"
    oud = [kp.parse_listing("Testhouse Oud", t) for t in R21_OUD]
    assert ["-".join(p.name_core) for p in oud] == ["oud-ember", "ember"], "r21: Testhouse Oud cores"
    assert kp.store_product_key(oud[0]) != kp.store_product_key(oud[1]), "r21: Testhouse Oud gives one key"


def test_ck2b_r22_maker_test_by_whole_phrase_q9(monkeypatch):
    """Ruling 108 (CK2b-F12 F1; it replaces the Q9 answer): N2 reads the house's short run as a house
    phrase, so a maker that is the short run is no copy."""
    kp = _kp()
    _clean(monkeypatch)
    a = kp.parse_listing("Testhouse Perfumes", R15_OWN)
    assert a.copy_signal is None and a.copy_maker is None, "r22: marked under Testhouse Perfumes"
    assert kp.store_product_key(a) is not None and a.name_core == ("ember", "nine"), \
        "r22: not keyed under Testhouse Perfumes"
    b = kp.parse_listing(TH, R15_OWN)
    assert b.copy_signal is None and kp.store_product_key(b) is not None, "r22: marked under Testhouse"
    assert b.name_core == ("ember", "nine"), "r22: core under Testhouse"
    c = kp.parse_listing("Testhouse Perfumes", R22_FULL)
    assert c.copy_signal is None and kp.store_product_key(c) is not None, "r22: the whole phrase marked"


# ---------------------------------------------------------------------------
# CONTROL rows (green at the base and after the build)
# ---------------------------------------------------------------------------

def test_ck2b_c01_the_import_reads_and_writes_no_switch(monkeypatch):
    import app.services
    from app.services import kb_service  # first: its import may load a dotenv file

    _clean(monkeypatch)
    data = json.loads(R1B.read_text(encoding="utf-8"))
    sides = [(p[s]["brand"], p[s]["title"]) for p in data["pairs"] for s in ("a", "b")] + _golden_sides()
    env_before = dict(os.environ)
    ids_before = [kb_service.kb_product_id(brand, title) for brand, title in sides]
    if importlib.util.find_spec(MODULE) is None:
        return  # the base: there is no module to import
    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    monkeypatch.delattr(app.services, "kb_parse", raising=False)
    importlib.import_module(MODULE)
    changed = sorted(k for k in set(os.environ) | set(env_before) if os.environ.get(k) != env_before.get(k))
    assert changed == [], "c01: the import changed the variables named %s" % changed
    ids_after = [kb_service.kb_product_id(brand, title) for brand, title in sides]
    moved = [n for n, (x, y) in enumerate(zip(ids_after, ids_before)) if x != y]
    assert moved == [], "c01: today's ids at indexes %s moved" % moved


def test_ck2b_c02_fences_over_the_two_code_files():
    for rel in (MODULE_REL, SCRIPT_REL):
        if not (ROOT / rel).is_file():
            continue  # the base: nothing to scan
        raw = _repo_bytes(rel)
        assert all(b < 128 for b in raw) and b"\r" not in raw, "c02: %s is not ASCII with LF only" % rel
        text = raw.decode("ascii")
        assert ("fet" + "cher") not in text.lower(), "c02: %s holds the census word" % rel
        if rel.startswith("app/"):
            hits = [name for name in SCRIPT_NAMES if name in text]
            assert hits == [], "c02: %s names scripts %s" % (rel, hits)
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                value = node.value
                assert not ("kb_service" in value and ("app." in value or "/" in value)), \
                    "c02: %s:%d holds a path of the kb service" % (rel, node.lineno)
                assert not re.fullmatch(r"kb_[a-z0-9_]+", value), "c02: %s:%d holds a kb_ literal" % (rel, node.lineno)
            elif isinstance(node, ast.Import):
                assert not any(a.name.endswith("kb_service") for a in node.names), "c02: %s imports it" % rel
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""] + ["%s.%s" % (node.module, a.name) for a in node.names]
                assert not any(m.endswith("kb_service") for m in mods), "c02: %s imports it" % rel
