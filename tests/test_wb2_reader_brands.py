"""WB2: the feed walker keeps more Woo products by their brand through reviewed spellings (S1 alone), behind
ONE switch, ENABLE_FEED_WALKER_BRAND_SPELLINGS, read with common.run_mode once per Woo host walk whose
ENABLE_FEED_WALKER_WOO_BRAND_ATTR is on: OFF (unset, blank, garbage and the word dry included) changes nothing;
dry (a truthy value) only adds the waiting terms as bounded log lines after the run's totals line; apply (the
word apply) uses the reviewed file data/feed_walker_brand_spellings.json, whose entry count the
walker pins in BRAND_SPELLINGS_ENTRIES. 18 RED rows and 7 CONTROL rows (spec SPEC_WB2.md section 5; R18 is the
pin of the relay's REPLY a45a).

RED rows (fail at base on an AssertionError only; the apply mode unless a row says dry):
  R01 a reviewed spelling is kept under the row's house; R02 the same term with a title naming another house
  of list A waits (spelling_conflict); R03 a reviewed new house keeps the term as written; R04 a list-A term
  whose title names a reviewed new house waits brand_attr_conflict; R05 an invented Arabic-script spelling is
  kept; R06 a refused file resolves nothing and logs one WARNING per walk with a reason word; R07 dry: the term
  line's fields and the cut fold, a constant format, no other page text; R08 dry: at most 200 lines, the most
  frequent first, ties by fold; R09 dry: one block per run after the totals line, counts summed over hosts;
  R10 dry: the suggested house; R11 dry: the conflict flag; R12 the mode table; R13 the own house of a
  resolved term; R14 the apply line; R15 one read of the switch per WB-on Woo host walk; R16 the shipped file;
  R17 the deploy file's watch line; R18 the committed entry count equals BRAND_SPELLINGS_ENTRIES and the walk
  that loads the file logs the loaded and the pinned count.
CONTROL rows (green at base and after the build):
  C01 every OFF spelling walks as unset; C02 with the WB switch off the switch is never read and changes
  nothing; C03 a brands-field brand wins in either mode; C04 the dry mode changes nothing but the term lines
  and never opens the file; C05 Shopify and other-host walks unchanged, the switch never read there; C06 the
  missing, ambiguous and conflict outcomes are never looked up or recorded; C07 a term holding a format or
  control character still waits and is never listed.

Rules of this file. The module imports the standard library only; the repository's modules and the precedent
test modules (the D09 rig, WB's helpers, the network guard) are imported inside the rows, so the file collects
at base. Each row removes every ENABLE_* variable and every knob first (WB's belt) and sets the switches it
needs itself. The walker runs on the D09 rig (fake fetch, clock, robots and in-memory client) over invented
example.com hosts, invented terms and titles; no test opens a socket. A house of list A is taken at run time
from the two files WB's _sources reads (the lexicon's fragrance.houses and FRAGRANCE_BRAND_KEYWORDS), never
written here, and every comparison that holds one is made before its assert, so a failure prints a boolean;
worlds reach the walk helpers as functions, never as arguments that hold page text. A missing constant, file
or line is an AssertionError inside a row (the file constant is set with raising=False), so every RED row
fails at base on its own assertion. A failure message names a row, a case, a field or a count, never a house,
a term or a title. Byte-level reads of repository files fold CRLF to LF on a Windows checkout only.
"""
import ast
import importlib
import json
import logging
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S1 = "ENABLE_FEED_WALKER_BRAND_SPELLINGS"
WB = "ENABLE_FEED_WALKER_WOO_BRAND_ATTR"
CK2A = "ENABLE_KB_PARSER_V2"
LEXICON_KNOB = "FRAGRANCE_LEXICON_PATH"
DATA_REL = "data/feed_walker_brand_spellings.json"
DATA_PATH = ROOT / "data" / "feed_walker_brand_spellings.json"
DEPLOY = ROOT / "railway.feedwalker.json"
WALKER = ROOT / "scripts" / "cron_feed_walker.py"
LOGGER = "cron_feed_walker"
#: a WB or CK2a switch on, and the walker's own dry run
ON = "true"
DRY_RUN = "true"
#: the walker's own apply run (rows written to the in-memory client)
APPLY_RUN = "apply"
APPLY = "apply"
#: every OFF spelling of the switch under common.run_mode (None removes it)
OFF_SPELLINGS = (None, "", "false", "0", "no", "off", "dry", "garbage")
#: the word apply in any letter case, padded
APPLY_SPELLINGS = ("apply", "APPLY", "  Apply  ", "aPpLy\t")
A = "wb2-woo-a.example.com"
B = "wb2-woo-b.example.com"
C = "wb2-woo-c.example.com"
SHOP = "wb2-shop-d.example.com"
OTHER = "wb2-other-e.example.com"
HOSTS = (A, B, C, SHOP, OTHER)
#: an invented new house and an invented reviewed spelling of it (the rows' file data)
FILE_HOUSE = "Zorvane Kell"
SPELLING = "Zorvane Kel"
REVIEWED = "2026-12-11"
#: invented titles that name no house of list A (_picks checks the premise at run time)
TITLE_PLAIN = "Velmira Brisolde 100ml"
TITLE_QUIET = "Nocturne Dunmoor 100ml"
TAIL = " Velmira 100ml"
#: an invented Arabic-script term, built from code points (the file stays ASCII)
AR_TERM = "".join(chr(c) for c in (0x0632, 0x0648, 0x0631, 0x0641, 0x0627, 0x0646))
#: a term whose fold is longer than 40 characters, the 40th character of the fold a space
LONG_TERM = "Zorvane Kell Velmira-Brisolde TARQUELLS Ombrisse & Saphrel"
ZWSP, LRM = chr(0x200B), chr(0x200E)
ACUTE = {"a": chr(0xE1), "e": chr(0xE9), "i": chr(0xED), "o": chr(0xF3), "u": chr(0xFA)}
NEW_PATTERN = DATA_REL
CLEANER_PATTERN = "app/services/kb_text_clean.py"
DEPLOY_PATTERN = "railway.feedwalker.json"
#: the deploy file's watch patterns at base, in order
EXISTING_PATTERNS = ["scripts/cron_feed_walker.py", "scripts/kb_seed_common.py", "scripts/feed_reader_salla.py",
                     "data/shopify_reader_only.json", "data/salla_reader_list.json", "scripts/feed_reader_zid.py",
                     "app/services/kb_text_clean.py", "railway.feedwalker.json"]
START_COMMAND = "python -m scripts.cron_feed_walker"
TERM_LINE = re.compile(r"(\S+) wb2_term count=(\d+) conflict=([01]) house=(.*) term=([^=]*)")
APPLY_LINE = re.compile(r"(\S+) wb2_spellings host=(\S+) from_spelling=(\d+) from_new_house=(\d+) "
                        r"spelling_conflict=(\d+)")
REFUSED_LINE = re.compile(r"(\S+) wb2_spellings host=(\S+) file refused \(([a-z]+)\)")
PIN_LINE = re.compile(r"(\S+) wb2_list host=(\S+) loaded=(\d+) pinned=(\d+)")
NEW_COUNTS = ("brand_from_spelling", "brand_from_new_house", "spelling_conflict")


# ---------------------------------------------------------------------------
# the precedent modules (imported when a row needs them), the belt, the walk
# ---------------------------------------------------------------------------

def _mods():
    """(the D09 rig module, WB's rows module)."""
    return (importlib.import_module("tests.test_s81_d09_feed_walker"),
            importlib.import_module("tests.test_wb_woo_brand_attr"))


def _walker():
    """(scripts.kb_seed_common, scripts.cron_feed_walker) through the D09 rig's loader."""
    d09, _wb = _mods()
    return d09._mods()


def _belt(monkeypatch):
    """WB's belt: every ENABLE_* variable and every knob removed first (then the rig's synthetic database
    names); the lexicon path knob removed too, so the lexicon is the repository's."""
    _d09, wb = _mods()
    wb._clean_env(monkeypatch)
    monkeypatch.delenv(LEXICON_KNOB, raising=False)


def _blob_bytes(path):
    """The file's bytes as the repository stores them (LF line ends): CRLF folded to LF only on a Windows
    checkout; the bytes as they are everywhere else."""
    raw = Path(path).read_bytes()
    if os.name == "nt":
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def _walk(monkeypatch, tmp_path, world, tag, s1=None, wb=ON, mode=APPLY_RUN, ck2a=None, reads=None):
    """One full walker run (``main``) of ``world()`` over the D09 rig with the switches given (None removes
    one): (rig, report, the reads of S1 during the run or None)."""
    d09, _wbm = _mods()
    ng = importlib.import_module("tests._netguard")
    common, fw = d09._mods()
    d09._set(monkeypatch, WB, wb)
    d09._set(monkeypatch, S1, s1)
    d09._set(monkeypatch, CK2A, ck2a)
    mark = len(reads) if reads is not None else 0
    merchants, routes = world()
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    rep = Path(tmp_path) / (tag + ".json")
    blocked = len(ng.blocked_records())
    code = d09._run(fw, mode, monkeypatch, ["--report", str(rep)])
    assert code == 0, "%s: main did not return 0" % tag
    assert rep.is_file(), "%s: the walker wrote no report" % tag
    escaped = len([r for r in ng.blocked_records()[blocked:] if any(h in str(r[2]) for h in HOSTS)])
    assert escaped == 0, "%s: %d network attempts named a host of this file" % (tag, escaped)
    count = len(reads) - mark if reads is not None else None
    return rig, d09._report(rep), count


def _file(monkeypatch, tmp_path, spellings=(), houses=(), version=1, name="spellings.json"):
    """A tmp spellings file at the walker's BRAND_SPELLINGS_FILE (set with raising=False: at base the constant
    does not exist). A spelling row is (term, house) or a dict, a house row a text or a dict; rows are
    reviewed REVIEWED unless given as dicts. Returns the path."""
    _common, fw = _walker()
    path = Path(tmp_path) / name
    rows = [r if isinstance(r, dict) else {"term": r[0], "house": r[1], "reviewed": REVIEWED} for r in spellings]
    hrows = [h if isinstance(h, dict) else {"house": h, "reviewed": REVIEWED} for h in houses]
    text = json.dumps({"version": version, "about": "an invented spellings file of a test", "spellings": rows,
                       "houses": hrows}, ensure_ascii=True, indent=1)
    path.write_text(text + "\n", encoding="utf-8")
    monkeypatch.setattr(fw, "BRAND_SPELLINGS_FILE", str(path), raising=False)
    return path


def _p(host, n, title, *terms, brands=()):
    """An invented Store API product on ``host`` (WB's builder; the D09 fixture's category, prices and
    stock) whose brands field names ``brands`` and, when terms are given, one pa_brand attribute with them."""
    _d09, wb = _mods()
    if terms:
        return wb._woo(host, n, title, brands=brands, attributes=[wb._pa_brand(*terms)])
    return wb._woo(host, n, title, brands=brands)


def _world(*hosts_products, shop=False, other=False):
    """(merchants, routes): Woo hosts in walk order, each with its products, then an optional Shopify host
    and an optional host of a mechanism no reader serves."""
    d09, wb = _mods()
    merchants, routes = [], {}
    for rank, (host, products) in enumerate(hosts_products, start=1):
        merchants.append(wb._woo_row(host, rank))
        routes.update(wb._woo_routes(host, products))
    if shop:
        merchants.append(d09._merchant(SHOP, rank=len(merchants) + 1))
        routes.update(wb._shop_routes(SHOP, [d09._shop_product(0)]))
    if other:
        merchants.append(d09._merchant(OTHER, mechanism="rest_json", rank=len(merchants) + 1))
    return merchants, routes


def _records(caplog, start):
    """The job's log records since ``start`` (the walker's and the seed helper's)."""
    d09, _wb = _mods()
    return [r for r in caplog.records[start:] if r.name in d09.G2_LOGGERS]


def _terms(records):
    """The term lines in order: [(count, conflict, house, term)]."""
    out = []
    for r in records:
        m = TERM_LINE.fullmatch(r.getMessage())
        if m:
            out.append((int(m.group(2)), int(m.group(3)), m.group(4), m.group(5)))
    return out


def _host(report, host):
    _d09, wb = _mods()
    return wb._host(report, host)


def _counts(report, host):
    """The host's report counts that are not zero."""
    return {k: v for k, v in _host(report, host)["counts"].items() if v}


def _stored(rig):
    """{stored product id: its brand}."""
    _d09, wb = _mods()
    return {pid: row.get("brand") for pid, row in wb._products(rig).items()}


def _writes(rig):
    _d09, wb = _mods()
    return wb._kb_writes(rig)


def _s1_reads(monkeypatch):
    """A recorder of every lookup of S1's name in os.environ (os.getenv, .get and ``in`` all reach
    __getitem__), proved live before any walk; monkeypatch undoes it."""
    env_class = type(os.environ)
    real = env_class.__getitem__
    seen = []

    def _getitem(self, name):
        if name == S1:
            seen.append(name)
        return real(self, name)

    monkeypatch.setattr(env_class, "__getitem__", _getitem)
    os.getenv(S1)
    os.environ.get(S1)
    _ = S1 in os.environ
    assert len(seen) == 3, "the read recorder does not see os.getenv, .get and in (%d)" % len(seen)
    del seen[:]
    return seen


def _snap(monkeypatch, tmp_path, caplog, world, tag, s1=None, wb=ON, reads=None):
    """A dry run and an apply run of ``world()`` with the switches given, recorded whole: requests, waits,
    events, client calls, stored ids, report, the job's log records apart from the term lines, and the term
    lines. Returns (snapshot, the reads of S1 over both runs or None)."""
    _d09, wbm = _mods()
    out, total = {}, 0
    for mode in (DRY_RUN, APPLY_RUN):
        start = len(caplog.records)
        rig, rep, n = _walk(monkeypatch, tmp_path, world, "%s_%s" % (tag, mode), s1=s1, wb=wb, mode=mode,
                            reads=reads)
        recs = _records(caplog, start)
        out[mode] = {"fetches": [dict(f) for f in rig.fetches], "sleeps": list(rig.sleeps),
                     "events": [list(e) for e in rig.events], "pf": [dict(k) for k in rig.pf_kwargs],
                     "db": wbm._db_calls(rig), "products": sorted(wbm._products(rig)), "report": rep,
                     "logs": [[r.name, r.levelno, r.getMessage()] for r in recs
                              if not TERM_LINE.fullmatch(r.getMessage())],
                     "terms": _terms(recs)}
        total += n or 0
    return out, (total if reads is not None else None)


def _logger_calls():
    """Every ``logger.<level>(...)`` call of the walker module: (format node, call node)."""
    tree = ast.parse(WALKER.read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "logger" and node.args):
            out.append((node.args[0], node))
    return out


def _calls_with(marker):
    """The walker's logger calls whose constant format holds ``marker``."""
    return [c for f, c in _logger_calls() if isinstance(f, ast.Constant) and isinstance(f.value, str)
            and marker in f.value]


def _call_rules(call):
    """True when the call has a constant format with %s and %d only, no keyword, and no f-string, no % or +
    operator and no str, repr, format, join or dumps call inside it."""
    fmt = call.args[0]
    if not (isinstance(fmt, ast.Constant) and isinstance(fmt.value, str)):
        return False
    if not set(re.findall(r"%.", fmt.value.replace("%%", ""))) <= {"%s", "%d"} or call.keywords:
        return False
    for node in ast.walk(call):
        if isinstance(node, ast.JoinedStr):
            return False
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)):
            return False
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("str", "repr", "format"):
            return False
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in (
                "format", "join", "dumps"):
            return False
    return True


def _truthy():
    """The house truthy set of common.run_mode, sorted (read from the module, never written here)."""
    common, _fw = _walker()
    return sorted(common._TRUTHY)


# ---------------------------------------------------------------------------
# list A at run time (never written in this file) and the suggestion rule
# ---------------------------------------------------------------------------

def _list_a():
    """(the lexicon's fragrance.houses in file order, FRAGRANCE_BRAND_KEYWORDS), raw: the two files WB's
    _sources reads."""
    from app.services import price_service as ps

    lex = json.loads((ROOT / "data" / "fragrance_lexicon.json").read_text(encoding="utf-8"))
    return list(lex["fragrance"]["houses"]), list(ps.FRAGRANCE_BRAND_KEYWORDS)


def _cands(fw, lex, kws):
    """The Latin houses of list A as the list writes them, with their broad forms, in printing order: the
    lexicon's houses in file order, then the keywords by code point."""
    out = []
    for name in list(lex) + sorted(k for k in kws if isinstance(k, str)):
        if isinstance(name, str) and not fw._arabic_script(name):
            form = fw._broad_words(name)
            if form:
                out.append((form, name))
    return out


def _first_with_form(cands, form):
    for f, name in cands:
        if f == form:
            return name
    return None


def _model_suggest(fw, cands, text):
    """The spec's suggestion rule (3.2 step 2): the house whose broad form equals the term's; failing that,
    the one maximal house the term's broad form holds as a run of whole words; else None."""
    words = fw._broad_words(text)
    hit = _first_with_form(cands, words)
    if hit is not None:
        return hit
    held = [form for form, _ in cands if fw._run_in(words, form)]
    top = {tuple(form) for form in held if not any(other != form and fw._run_in(other, form) for other in held)}
    if len(top) != 1:
        return None
    return _first_with_form(cands, list(next(iter(top))))


def _accented(word):
    """``word`` with its first lower-case vowel accented, or None."""
    for i, ch in enumerate(word):
        if ch in ACUTE:
            return word[:i] + ACUTE[ch] + word[i + 1:]
    return None


class _Picks:
    """The houses of list A the rows use (texts kept out of every failure message)."""


def _picks():
    """h: the first two-word Latin lexicon house (ASCII letters, no word "and") whose & spelling, entity
    spelling, accented spelling and a term holding it among invented words all wait brand_attr_unresolved
    today and suggest it, and whose title (h + TAIL) names no other house; x: the first one-word lexicon house
    of five or more letters, sharing no word with h, whose title (x + TAIL) names x alone, which names h's
    title as another house and is named as one by it, and which with h makes a term holding two houses."""
    _common, fw = _walker()
    lex, kws = _list_a()
    houses, broad = fw._attr_houses(), fw._broad_houses()
    cands = _cands(fw, lex, kws)
    p = _Picks()
    p.h = None
    for entry in lex:
        m = re.fullmatch(r"([A-Za-z]{3,}) ([A-Za-z]{3,})", entry) if isinstance(entry, str) else None
        if m is None or "and" in (m.group(1).lower(), m.group(2).lower()):
            continue
        w1, w2 = m.group(1), m.group(2)
        acc = _accented(w1)
        if acc is None:
            continue
        spell = {"amp": w1 + " & " + w2, "ent": w1 + " &amp; " + w2, "accent": acc + " " + w2,
                 "hold": "Qelvoran " + entry + " Brisolde"}
        title = entry + TAIL
        ok = (fw._fold(entry) in houses and fw._broad_words(entry) == [w1.lower(), w2.lower()]
              and _first_with_form(cands, fw._broad_words(entry)) == entry
              and all(fw._fold(s) not in houses for s in spell.values())
              and all(_model_suggest(fw, cands, s) == entry for s in spell.values())
              and not fw._names_other_house(title, fw._fold(entry), houses)
              and not fw._broad_other_house(title, entry, broad))
        if ok:
            p.h, p.w1, p.w2, p.spell = entry, w1, w2, spell
            break
    found = p.h is not None
    assert found, "premise: no two-word lexicon house meets the rows' premises"
    p.x = None
    for entry in lex:
        if not (isinstance(entry, str) and re.fullmatch(r"[A-Za-z]{5,}", entry)):
            continue
        if entry.lower() in (p.w1.lower(), p.w2.lower()):
            continue
        title = entry + TAIL
        both = p.h + " " + entry
        ok = (fw._fold(entry) in houses and fw._names_other_house(title, "", houses)
              and not fw._names_other_house(title, fw._fold(entry), houses)
              and not fw._broad_other_house(title, entry, broad)
              and fw._fold(both) not in houses and _model_suggest(fw, cands, both) is None
              and fw._names_other_house(p.h + TAIL, fw._fold(entry), houses)
              and fw._names_other_house(title, fw._fold(p.h), houses)
              and _first_with_form(cands, fw._broad_words(entry)) == entry)
        if ok:
            p.x, p.both = entry, both
            break
    found = p.x is not None
    assert found, "premise: no one-word lexicon house meets the rows' premises"
    for title in (TITLE_PLAIN, TITLE_QUIET, FILE_HOUSE + TAIL, "Zorvane Kell Brisolde 100ml"):
        named = fw._names_other_house(title, "", houses) or fw._broad_other_house(title, "", broad)
        assert not named, "premise: an invented title names a house of list A"
    return p


# ---------------------------------------------------------------------------
# RED rows (fail at base on their own assertion)
# ---------------------------------------------------------------------------

def test_wb2_r01_reviewed_spelling_kept_under_the_rows_house(monkeypatch, tmp_path):
    _belt(monkeypatch)
    from app.services import kb_service as kb

    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])
    rig, rep, _n = _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, TITLE_PLAIN, SPELLING)])), "r01",
                         s1=APPLY)
    pid = kb.kb_product_id(FILE_HOUSE, TITLE_PLAIN)
    assert pid is not None, "R01: premise: no juice id for the row's house and the title"
    c = _counts(rep, A)
    assert c.get("brand_from_spelling") == 1, "R01: brand_from_spelling is %r, want 1" % c.get("brand_from_spelling")
    assert (c.get("brand_attr_unresolved"), c.get("brand_attr_wait")) == (1, 1), (
        "R01: WB's unresolved and wait counts are not once each: %r" % sorted(c.items()))
    assert "no_brand" not in c, "R01: the kept product was counted no_brand"
    stored = _stored(rig)
    assert list(stored) == [pid], "R01: %d stored ids, not the one kb_product_id(<house>, title)" % len(stored)
    assert stored[pid] == FILE_HOUSE, "R01: the stored brand is not the row's house"


def test_wb2_r02_spelling_waits_when_the_title_names_another_house(monkeypatch, tmp_path):
    _belt(monkeypatch)
    picks = _picks()
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])
    rig, rep, _n = _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, picks.x + TAIL, SPELLING)])), "r02",
                         s1=APPLY)
    c = _counts(rep, A)
    assert c.get("spelling_conflict") == 1, "R02: spelling_conflict is %r, want 1" % c.get("spelling_conflict")
    assert c.get("no_brand") == 1, "R02: no_brand is %r, want 1" % c.get("no_brand")
    assert (c.get("brand_attr_unresolved"), c.get("brand_attr_wait")) == (1, 1), "R02: WB's counts moved"
    assert "brand_from_spelling" not in c, "R02: the product was counted brand_from_spelling"
    nothing = _stored(rig) == {} and _writes(rig) == []
    assert nothing, "R02: a waiting product was stored"


def test_wb2_r03_new_house_kept_under_the_term_as_written(monkeypatch, tmp_path):
    _belt(monkeypatch)
    from app.services import kb_service as kb

    written = "  " + FILE_HOUSE.upper() + " "
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])
    rig, rep, _n = _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, TITLE_PLAIN, written)])), "r03",
                         s1=APPLY)
    pid = kb.kb_product_id(written.strip(), TITLE_PLAIN)
    assert pid is not None, "R03: premise: no juice id for the term and the title"
    c = _counts(rep, A)
    assert c.get("brand_from_new_house") == 1, "R03: brand_from_new_house is %r, want 1" % c.get(
        "brand_from_new_house")
    assert (c.get("brand_attr_unresolved"), c.get("brand_attr_wait")) == (1, 1), "R03: WB's counts moved"
    assert "no_brand" not in c and "brand_from_spelling" not in c, "R03: counted no_brand or as a spelling"
    stored = _stored(rig)
    assert list(stored) == [pid], "R03: %d stored ids, not the one kb_product_id(<term>, title)" % len(stored)
    assert stored[pid] == written.strip(), "R03: the stored brand is not the term as written, stripped"


def test_wb2_r04_list_a_term_waits_when_the_title_names_a_new_house(monkeypatch, tmp_path):
    _belt(monkeypatch)
    picks = _picks()
    _file(monkeypatch, tmp_path, houses=[FILE_HOUSE])
    rig, rep, _n = _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, FILE_HOUSE + TAIL, picks.x)])), "r04",
                         s1=APPLY)
    c = _counts(rep, A)
    assert (c.get("brand_attr_conflict"), c.get("brand_attr_wait"), c.get("no_brand")) == (1, 1, 1), (
        "R04: the list-A term was not held back as brand_attr_conflict: %r" % sorted(c.items()))
    assert "brand_from_attr" not in c, "R04: the list-A term was kept"
    nothing = _stored(rig) == {} and _writes(rig) == []
    assert nothing, "R04: a waiting product was stored"


def test_wb2_r05_arabic_script_spelling_kept(monkeypatch, tmp_path):
    _belt(monkeypatch)
    from app.services import kb_service as kb

    _file(monkeypatch, tmp_path, spellings=[(AR_TERM, FILE_HOUSE)], houses=[FILE_HOUSE])
    rig, rep, _n = _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, TITLE_PLAIN, AR_TERM)])), "r05",
                         s1=APPLY)
    pid = kb.kb_product_id(FILE_HOUSE, TITLE_PLAIN)
    c = _counts(rep, A)
    assert c.get("brand_from_spelling") == 1, "R05: the Arabic-script spelling was not resolved"
    assert "no_brand" not in c, "R05: the kept product was counted no_brand"
    stored = _stored(rig)
    assert pid is not None and list(stored) == [pid] and stored[pid] == FILE_HOUSE, (
        "R05: not stored once under the row's house")


def test_wb2_r06_a_refused_file_resolves_nothing_and_warns_once(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    picks = _picks()
    _common, fw = _walker()
    valid = (SPELLING, FILE_HOUSE)
    cases = {
        "version": dict(spellings=[valid], houses=[FILE_HOUSE], version=2),
        "unknown_house": dict(spellings=[valid, ("Ombrisse Vale", "Tarquell Nine")], houses=[FILE_HOUSE]),
        "repeated_fold": dict(spellings=[valid, ("zorvane-KEL", FILE_HOUSE)], houses=[FILE_HOUSE]),
        "term_is_list_a": dict(spellings=[valid, (picks.x.upper(), FILE_HOUSE)], houses=[FILE_HOUSE]),
        "house_is_a_term": dict(spellings=[valid, ("Ombrisse-Vale", FILE_HOUSE)], houses=[FILE_HOUSE, "Ombrisse Vale"]),
        "format_char": dict(spellings=[valid, ("Ombrisse" + ZWSP + "Vale", FILE_HOUSE)], houses=[FILE_HOUSE]),
        "bad_date": dict(spellings=[valid, {"term": "Ombrisse Vale", "house": FILE_HOUSE, "reviewed": "11 Dec 2026"}],
                         houses=[FILE_HOUSE]),
    }
    texts = [SPELLING, FILE_HOUSE, "Ombrisse", "Tarquell", "zorvane", "11 Dec"]
    caplog.set_level(logging.INFO)
    for i, case in enumerate(["missing"] + list(cases)):
        if case == "missing":
            monkeypatch.setattr(fw, "BRAND_SPELLINGS_FILE", str(Path(tmp_path) / "absent.json"), raising=False)
        else:
            _file(monkeypatch, tmp_path, name="r06_%d.json" % i, **cases[case])
        start = len(caplog.records)
        rig, rep, _n = _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, TITLE_PLAIN, SPELLING)])),
                             "r06_%d" % i, s1=APPLY)
        c = _counts(rep, A)
        assert not set(NEW_COUNTS) & set(c), "R06: case %s: a refused file resolved a product" % case
        assert (c.get("brand_attr_unresolved"), c.get("no_brand")) == (1, 1), "R06: case %s: WB's counts" % case
        assert _stored(rig) == {}, "R06: case %s: a product was stored" % case
        recs = [r for r in _records(caplog, start) if r.levelno == logging.WARNING and r.name == LOGGER]
        refused = [r for r in recs if REFUSED_LINE.fullmatch(r.getMessage())]
        assert len(refused) == 1, "R06: case %s: %d refused-file warnings, want 1 per walk" % (case, len(refused))
        rec = refused[0]
        constant = isinstance(rec.msg, str) and A not in rec.msg
        assert constant, "R06: case %s: the warning has no constant format" % case
        assert set(re.findall(r"%.", rec.msg.replace("%%", ""))) <= {"%s", "%d"}, "R06: case %s: directives" % case
        args = rec.args if isinstance(rec.args, tuple) else ()
        word_ok = bool(len(args) == 3 and args[1] == A and isinstance(args[2], str) and re.fullmatch(r"[a-z]+", args[2]))
        assert word_ok, "R06: case %s: the warning's arguments are not the prefix, the host and a reason word" % case
        msg = rec.getMessage().casefold()
        leaked = [t for t in texts if t.casefold() in msg]
        assert not leaked, "R06: case %s: file text reached the warning" % case


def test_wb2_r07_dry_term_line_fields_and_cut_fold(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    _common, fw = _walker()
    d09, wb = _mods()
    prefix = d09._attr(fw, "PREFIX")
    want = wb._fold(LONG_TERM)[:40].rstrip(" ")
    assert len(wb._fold(LONG_TERM)) > 40 and len(want) == 39, "R07: premise: the fold is not longer than 40"
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _rig, rep, _n = _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, TITLE_QUIET, LONG_TERM)])), "r07",
                          s1=_truthy()[0], mode=DRY_RUN)
    recs = _records(caplog, start)
    lines = [r for r in recs if TERM_LINE.fullmatch(r.getMessage())]
    assert len(lines) == 1, "R07: %d term lines, want 1" % len(lines)
    rec = lines[0]
    assert rec.levelno == logging.INFO, "R07: the term line is not INFO"
    assert _terms(lines) == [(1, 0, "-", want)], "R07: the line's count, conflict, house or cut fold differs"
    constant = isinstance(rec.msg, str) and want not in rec.msg and A not in rec.msg
    assert constant, "R07: the term line has no constant format"
    assert set(re.findall(r"%.", rec.msg.replace("%%", ""))) <= {"%s", "%d"}, "R07: directives other than %s, %d"
    args = rec.args if isinstance(rec.args, tuple) else ()
    kinds = [type(a).__name__ for a in args]
    assert kinds == ["str", "int", "int", "str", "str"] and args[0] == prefix, "R07: the line's arguments differ"
    hidden = [LONG_TERM, "Nocturne", "Dunmoor", "12500", "125.00", "12.500"]
    for r in recs:
        msg = r.getMessage().casefold()
        leaked = [t for t in hidden if t.casefold() in msg]
        assert not leaked, "R07: the term as written, a title word or a price reached the log"
    line = rec.getMessage()
    assert A not in line and "https://" not in line and "/product/" not in line, "R07: the term line carries the host"
    calls = _calls_with(" wb2_term count=")
    assert len(calls) == 1, "R07: %d logger calls carry the term line, want 1" % len(calls)
    assert all(_call_rules(c) for c in _calls_with("wb2_")), "R07: a WB2 logger call breaks the format rules"
    assert _host(rep, A)["kept"] == 0, "R07: the dry mode kept a product"


def test_wb2_r08_dry_at_most_200_lines_most_frequent_first(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    letters = "bcdfghjklmnpqrstvwxz"
    singles = ["zorq %s%s" % (a, b) for a in letters[:10] for b in letters][:199]
    plan = [(A, ["zorq hiq", "zorq miq"] + singles[:66]), (B, ["zorq hiq", "zorq miq"] + singles[66:132]),
            (C, ["zorq hiq"] + singles[132:])]
    spec = [(host, [_p(host, n, TITLE_QUIET, t) for n, t in enumerate(terms, start=1)]) for host, terms in plan]
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _rig, _rep, _n = _walk(monkeypatch, tmp_path, lambda: _world(*spec), "r08", s1=_truthy()[0], mode=DRY_RUN)
    got = _terms(_records(caplog, start))
    assert len(got) == 200, "R08: %d term lines for 201 waiting terms, want 200" % len(got)
    assert [g[:1] + g[3:] for g in got[:2]] == [(3, "zorq hiq"), (2, "zorq miq")], "R08: the most frequent are not first"
    rest = [g[3] for g in got[2:]]
    assert all(g[0] == 1 for g in got[2:]) and rest == sorted(rest), "R08: ties are not ordered by fold"
    assert max(singles) not in rest and rest == sorted(singles)[:198], "R08: not the least frequent left out"


def test_wb2_r09_dry_one_block_per_run_after_the_totals_line(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)

    def world():
        return _world((A, [_p(A, 1, TITLE_QUIET, "zorq twin"), _p(A, 2, TITLE_PLAIN, "zorq solo")]),
                      (B, [_p(B, 1, TITLE_QUIET, "zorq twin")]))

    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _rig, _rep, _n = _walk(monkeypatch, tmp_path, world, "r09", s1=_truthy()[0], mode=DRY_RUN)
    recs = _records(caplog, start)
    msgs = [r.getMessage() for r in recs]
    got = _terms(recs)
    assert got == [(2, 0, "-", "zorq twin"), (1, 0, "-", "zorq solo")], "R09: not one line per term, summed"
    first = min(i for i, m in enumerate(msgs) if TERM_LINE.fullmatch(m))
    totals = [i for i, m in enumerate(msgs) if " totals " in m]
    assert len(totals) == 1 and totals[0] < first, "R09: the term lines do not follow the totals line"
    hosts_seen = [i for i, m in enumerate(msgs) if " host=" in m]
    assert hosts_seen and max(hosts_seen) < first, "R09: a term line sits between host lines"


def test_wb2_r10_dry_suggested_house(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    picks = _picks()
    _common, fw = _walker()
    cases = [("accent", picks.spell["accent"], picks.h), ("amp", picks.spell["amp"], picks.h),
             ("entity", picks.spell["ent"], picks.h), ("held", picks.spell["hold"], picks.h),
             ("two_houses", picks.both, "-"), ("none", "Ombrisse Tarquell", "-")]

    def world():
        return _world((A, [_p(A, n, TITLE_QUIET, term) for n, (_c, term, _w) in enumerate(cases, start=1)]))

    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _rig, _rep, _n = _walk(monkeypatch, tmp_path, world, "r10", s1=_truthy()[0], mode=DRY_RUN)
    got = {g[3]: g for g in _terms(_records(caplog, start))}
    for case, term, want in cases:
        line = got.get(fw._fold(term)[:40].rstrip(" "))
        assert line is not None, "R10: case %s: no term line" % case
        same = line[2] == want
        assert same, "R10: case %s: the suggested house differs" % case


def test_wb2_r11_dry_conflict_flag(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    picks = _picks()
    _common, fw = _walker()
    products = [("a", picks.spell["accent"], picks.x + TAIL, 1), ("b", picks.spell["amp"], picks.h + TAIL, 0),
                ("c", "Qelvoran Brisolde", picks.x + TAIL, 1), ("d", "Ombrisse Tarquell", TITLE_QUIET, 0),
                ("e", "Velq Ondo", TITLE_QUIET, 1), ("e", "Velq Ondo", picks.x + TAIL, 1)]

    def world():
        return _world((A, [_p(A, n, title, term) for n, (_c, term, title, _f) in enumerate(products, start=1)]))

    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _rig, _rep, _n = _walk(monkeypatch, tmp_path, world, "r11", s1=_truthy()[0], mode=DRY_RUN)
    got = {g[3]: g for g in _terms(_records(caplog, start))}
    for case, term, _title, flag in products:
        line = got.get(fw._fold(term)[:40].rstrip(" "))
        assert line is not None, "R11: case %s: no term line" % case
        seen = line[1]
        assert seen == flag, "R11: case %s: conflict=%d, want %d" % (case, seen, flag)
    count_e = got[fw._fold("Velq Ondo")][0]
    assert count_e == 2, "R11: case e: the fold's count is %d, want 2" % count_e


def test_wb2_r12_mode_table(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    reviewed, waiting = "zorvane kel", "ombrisse tarquell"
    _file(monkeypatch, tmp_path, spellings=[(reviewed, FILE_HOUSE)], houses=[FILE_HOUSE])

    def world():
        return _world((A, [_p(A, 1, TITLE_PLAIN, reviewed), _p(A, 2, TITLE_QUIET, waiting)]))

    caplog.set_level(logging.INFO)
    _rig, rep, _n = _walk(monkeypatch, tmp_path, world, "r12_off", s1=None, mode=DRY_RUN)
    kept_off = _host(rep, A)["kept"]
    for i, value in enumerate(_truthy()):
        start = len(caplog.records)
        _rig, rep, _n = _walk(monkeypatch, tmp_path, world, "r12_dry_%d" % i, s1=value, mode=DRY_RUN)
        folds = sorted(g[3] for g in _terms(_records(caplog, start)))
        assert folds == [waiting, reviewed], "R12: truthy spelling %d: the term lines are not the two terms" % i
        c = _counts(rep, A)
        assert _host(rep, A)["kept"] == kept_off and not set(NEW_COUNTS) & set(c), (
            "R12: truthy spelling %d: the dry mode kept a product or counted one" % i)
    for i, value in enumerate(APPLY_SPELLINGS):
        start = len(caplog.records)
        _rig, rep, _n = _walk(monkeypatch, tmp_path, world, "r12_apply_%d" % i, s1=value, mode=DRY_RUN)
        assert _terms(_records(caplog, start)) == [], "R12: apply spelling %d wrote term lines" % i
        c = _counts(rep, A)
        assert _host(rep, A)["kept"] == kept_off + 1 and c.get("brand_from_spelling") == 1, (
            "R12: apply spelling %d did not keep the reviewed product" % i)


def test_wb2_r13_own_house_of_a_resolved_term(monkeypatch, tmp_path):
    _belt(monkeypatch)
    picks = _picks()
    accented = "Z" + chr(0xF6) + "rvane Kell"
    amp = "Zorvane & Kell"
    _file(monkeypatch, tmp_path, name="r13_new.json", spellings=[(amp, FILE_HOUSE), (accented, FILE_HOUSE)],
          houses=[FILE_HOUSE])

    def world_new():
        return _world((A, [_p(A, 1, FILE_HOUSE + TAIL, amp), _p(A, 2, "Zorvane Kell Brisolde 100ml", accented)]))

    rig, rep, _n = _walk(monkeypatch, tmp_path, world_new, "r13_new", s1=APPLY)
    c = _counts(rep, A)
    assert c.get("brand_from_spelling") == 2, "R13: new house: %r of 2 spellings resolved" % c.get("brand_from_spelling")
    assert (c.get("brand_attr_unresolved"), c.get("brand_attr_wait")) == (2, 2), "R13: new house: WB's counts"
    assert "no_brand" not in c and "spelling_conflict" not in c, "R13: new house: a spelling waited for its own house"
    stored = _stored(rig)
    assert len(stored) == 2 and set(stored.values()) == {FILE_HOUSE}, "R13: new house: not stored under the house"
    _file(monkeypatch, tmp_path, name="r13_list.json", spellings=[(picks.spell["amp"], picks.h)])
    rig, rep, _n = _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, picks.h + TAIL, picks.spell["amp"])])),
                         "r13_list", s1=APPLY)
    c = _counts(rep, A)
    assert c.get("brand_from_spelling") == 1, "R13: list-A house: the & spelling was not resolved"
    assert (c.get("brand_attr_unresolved"), c.get("brand_attr_wait")) == (1, 1), "R13: list-A house: WB's counts"
    assert "no_brand" not in c and "spelling_conflict" not in c, "R13: list-A house: it waited for its own house"
    brands = list(_stored(rig).values())
    under_house = len(brands) == 1 and brands[0] == picks.h
    assert under_house, "R13: list-A house: not stored once under the house"


def test_wb2_r14_apply_line_per_woo_host_walk(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    _common, fw = _walker()
    d09, _wb = _mods()
    prefix = d09._attr(fw, "PREFIX")
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])

    def world():
        return _world((A, [_p(A, 1, TITLE_PLAIN, SPELLING)]), (B, [_p(B, 1, TITLE_QUIET, "Ombrisse Tarquell")]),
                      shop=True)

    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _rig, rep, _n = _walk(monkeypatch, tmp_path, world, "r14", s1=APPLY, ck2a=ON)
    recs = _records(caplog, start)
    msgs = [r.getMessage() for r in recs]
    for host in (A, B):
        mine = [i for i, m in enumerate(msgs) if APPLY_LINE.fullmatch(m) and APPLY_LINE.fullmatch(m).group(2) == host]
        assert len(mine) == 1, "R14: %d apply lines for a Woo host walk, want 1" % len(mine)
        i = mine[0]
        wb_line = [j for j, m in enumerate(msgs) if " woo_brand_attr host=%s " % host in m]
        clean = [j for j, m in enumerate(msgs) if " clean host=%s " % host in m]
        assert len(wb_line) == 1 and len(clean) == 1, "R14: premise: WB's or CK2a's line missing"
        assert wb_line[0] < i < clean[0], "R14: the apply line is not between WB's line and CK2a's line"
        rec = recs[i]
        constant = rec.levelno == logging.INFO and isinstance(rec.msg, str) and host not in rec.msg
        assert constant, "R14: the apply line is not INFO with a constant format"
        args = rec.args if isinstance(rec.args, tuple) else ()
        ints = len(args) == 5 and all(type(a) is int for a in args[2:])
        assert ints and args[0] == prefix and args[1] == host, "R14: the line's arguments are not the host and ints"
        counts = _host(rep, host)["counts"]
        assert list(args[2:]) == [counts.get(k, 0) for k in NEW_COUNTS], "R14: the line's ints are not the report's"
    assert not [m for m in msgs if APPLY_LINE.fullmatch(m) and SHOP in m], "R14: an apply line for the Shopify host"
    assert _terms(recs) == [], "R14: the apply mode wrote term lines"
    calls = _calls_with(" wb2_spellings host=%s from_spelling=")
    assert len(calls) == 1 and _call_rules(calls[0]), "R14: the apply line's logger call breaks the rules"


def test_wb2_r15_one_read_per_wb_on_woo_host_walk(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])

    def world():
        return _world((A, [_p(A, 1, TITLE_PLAIN, SPELLING), _p(A, 2, TITLE_QUIET, "Ombrisse Tarquell"),
                           _p(A, 3, TITLE_QUIET)]),
                      (B, [_p(B, 1, TITLE_QUIET, "Velq Ondo"), _p(B, 2, TITLE_PLAIN, "Velq Yarn")]),
                      shop=True, other=True)

    reads = _s1_reads(monkeypatch)
    for i, value in enumerate((None, _truthy()[0], APPLY, "false", "dry")):
        _rig, rep, n = _walk(monkeypatch, tmp_path, world, "r15_%d" % i, s1=value, mode=DRY_RUN, reads=reads)
        walks = [(h["host"], h["reason"]) for h in rep["hosts"]]
        assert walks == [(A, "ok"), (B, "ok"), (SHOP, "ok"), (OTHER, "no_reader")], "R15: premise: the walks"
        assert n == 2, "R15: value %d: %r reads of the switch for two Woo host walks, want 2" % (i, n)


def test_wb2_r16_the_shipped_file(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    assert DATA_PATH.is_file(), "R16: the spellings file is missing"
    obj = json.loads(_blob_bytes(DATA_PATH).decode("utf-8"))
    assert isinstance(obj, dict) and type(obj.get("version")) is int and obj["version"] == 1, "R16: not version 1"
    assert isinstance(obj.get("spellings"), list) and isinstance(obj.get("houses"), list), "R16: the shipped file has no spellings and houses lists"
    assert isinstance(obj.get("about"), str), "R16: no about text"

    def world():
        return _world((A, [_p(A, 1, TITLE_PLAIN, FILE_HOUSE), _p(A, 2, TITLE_QUIET, SPELLING)]))

    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep, _n = _walk(monkeypatch, tmp_path, world, "r16", s1=APPLY)
    c = _counts(rep, A)
    assert not set(NEW_COUNTS) & set(c) and _stored(rig) == {}, "R16: a product resolved from the shipped file"
    warned = [r for r in _records(caplog, start) if REFUSED_LINE.fullmatch(r.getMessage())]
    assert warned == [], "R16: the shipped file was refused"


def test_wb2_r17_deploy_file_watches_the_spellings_file():
    cfg = json.loads(DEPLOY.read_text(encoding="utf-8"))
    pats = cfg["build"]["watchPatterns"]
    assert NEW_PATTERN in pats, "R17: the spellings file is not watched"
    at = pats.index(NEW_PATTERN)
    assert pats.index(CLEANER_PATTERN) < at < pats.index(DEPLOY_PATTERN), (
        "R17: the pattern is not after the cleaner's and before the deploy file's own")
    assert [p for p in pats if p in EXISTING_PATTERNS] == EXISTING_PATTERNS, "R17: the existing patterns moved"
    assert cfg["deploy"]["startCommand"] == START_COMMAND, "R17: the start command changed"


def test_wb2_r18_committed_entry_count_is_the_pinned_constant(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    _common, fw = _walker()
    d09, _wb = _mods()
    assert DATA_PATH.is_file(), "R18: the spellings file is missing"
    obj = json.loads(_blob_bytes(DATA_PATH).decode("utf-8"))
    lists = isinstance(obj, dict) and isinstance(obj.get("spellings"), list) and isinstance(obj.get("houses"), list)
    assert lists, "R18: the spellings file has no spellings and houses lists"
    n = len(obj["spellings"]) + len(obj["houses"])
    pinned = getattr(fw, "BRAND_SPELLINGS_ENTRIES", None)
    assert type(pinned) is int, "R18: the walker holds no int BRAND_SPELLINGS_ENTRIES"
    assert n == pinned, "R18: the committed file holds %d entries, the walker pins %d" % (n, pinned)
    prefix = d09._attr(fw, "PREFIX")
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    _walk(monkeypatch, tmp_path, lambda: _world((A, [_p(A, 1, TITLE_PLAIN, SPELLING)])), "r18", s1=APPLY,
          mode=DRY_RUN)
    recs = [r for r in _records(caplog, start) if PIN_LINE.fullmatch(r.getMessage())]
    assert len(recs) == 1, "R18: %d pin lines for the walk that loads the file, want 1" % len(recs)
    want = "%s wb2_list host=%s loaded=%d pinned=%d" % (prefix, A, 2, pinned)
    assert recs[0].getMessage() == want and recs[0].levelno == logging.INFO, "R18: the pin line differs"
    calls = _calls_with(" wb2_list ")
    assert len(calls) == 1 and _call_rules(calls[0]), "R18: the pin line's logger call breaks the rules"


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_wb2_c01_every_off_spelling_walks_as_unset(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    d09, wb = _mods()
    caplog.set_level(logging.INFO)
    for w, world in enumerate((wb._w1, wb._r19_world)):
        d09._set(monkeypatch, S1, None)
        ref = wb._snap(monkeypatch, tmp_path, caplog, world, ON, "c01_ref_%d" % w)
        for s in ref.values():
            lines = [m for _n, _l, m in s["logs"] if TERM_LINE.fullmatch(m)]
            assert not lines, "C01: world %d: a term line with S1 unset" % w
            new = [k for h in s["report"]["hosts"] for k in h["counts"] if k in NEW_COUNTS]
            assert not new, "C01: world %d: a new count with S1 unset" % w
        for i, value in enumerate(OFF_SPELLINGS[1:]):
            d09._set(monkeypatch, S1, value)
            got = wb._snap(monkeypatch, tmp_path, caplog, world, ON, "c01_%d_%d" % (w, i))
            same = got == ref
            assert same, "C01: world %d, OFF spelling %d: the walk moved" % (w, i)


def test_wb2_c02_wb_off_the_switch_is_never_read(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])

    def world():
        return _world((A, [_p(A, 1, TITLE_PLAIN, SPELLING), _p(A, 2, TITLE_QUIET, "Ombrisse Tarquell")]),
                      (B, [_p(B, 1, TITLE_QUIET, FILE_HOUSE)]))

    reads = _s1_reads(monkeypatch)
    caplog.set_level(logging.INFO)
    ref, n = _snap(monkeypatch, tmp_path, caplog, world, "c02_ref", s1=None, wb=None, reads=reads)
    assert n == 0, "C02: the switch was read with the WB switch off and S1 unset"
    for i, value in enumerate((_truthy()[0], APPLY, "  APPLY ", "dry")):
        got, n = _snap(monkeypatch, tmp_path, caplog, world, "c02_%d" % i, s1=value, wb=None, reads=reads)
        assert n == 0, "C02: value %d: %d reads of the switch with the WB switch off" % (i, n)
        same = got == ref
        assert same, "C02: value %d: the walk moved with the WB switch off" % i


def test_wb2_c03_a_brands_field_brand_wins(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])
    _common, fw = _walker()

    def world():
        return _world((A, [_p(A, 1, TITLE_QUIET, "Ombrisse Tarquell"),
                           _p(A, 2, TITLE_PLAIN, SPELLING, brands=("Brand Qelvoran",)),
                           _p(A, 3, "Saphrel Nocturne 100ml", "Velq Yarn", brands=("Brand Tarquell",))]))

    caplog.set_level(logging.INFO)
    ref, _n = _snap(monkeypatch, tmp_path, caplog, world, "c03_ref", s1=None)
    hidden = {fw._fold(SPELLING), fw._fold("Velq Yarn")}
    for i, value in enumerate((APPLY, _truthy()[0])):
        got, _n = _snap(monkeypatch, tmp_path, caplog, world, "c03_%d" % i, s1=value)
        for mode in got:
            same_ids = got[mode]["products"] == ref[mode]["products"]
            assert same_ids, "C03: value %d: the stored ids moved" % i
            g, r = _host(got[mode]["report"], A), _host(ref[mode]["report"], A)
            same_kept = (g["kept"], g["samples"]) == (r["kept"], r["samples"])
            assert same_kept, "C03: value %d: the kept products moved" % i
            looked_up = set(NEW_COUNTS) & {k for k, v in g["counts"].items() if v}
            assert not looked_up, "C03: value %d: a branded product was looked up" % i
            listed = [t for t in got[mode]["terms"] if t[3] in hidden]
            assert not listed, "C03: value %d: a branded product's term was listed" % i


def test_wb2_c04_dry_mode_adds_the_term_lines_only(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    path = _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])
    _common, fw = _walker()
    loads, reads = [], []

    def _loader(*_a, **_k):
        loads.append(1)
        raise AssertionError("C04: the reviewed file's loader was called in the dry mode")

    monkeypatch.setattr(fw, "brand_spellings", _loader, raising=False)
    real_read_text = Path.read_text

    def _read_text(self, *args, **kwargs):
        reads.append(Path(self).name)
        return real_read_text(self, *args, **kwargs)

    def world():
        return _world((A, [_p(A, 1, TITLE_PLAIN, SPELLING), _p(A, 2, TITLE_QUIET, "Ombrisse Tarquell"),
                           _p(A, 3, TITLE_QUIET, FILE_HOUSE)]))

    caplog.set_level(logging.INFO)
    ref, _n = _snap(monkeypatch, tmp_path, caplog, world, "c04_ref", s1=None)
    monkeypatch.setattr(Path, "read_text", _read_text)
    for i, value in enumerate(_truthy()):
        got, _n = _snap(monkeypatch, tmp_path, caplog, world, "c04_%d" % i, s1=value)
        for mode in got:
            mine = {k: v for k, v in got[mode].items() if k != "terms"}
            theirs = {k: v for k, v in ref[mode].items() if k != "terms"}
            same = mine == theirs
            assert same, "C04: truthy spelling %d, run %s: more than the term lines moved" % (i, mode)
    assert not loads, "C04: the reviewed file was loaded in the dry mode"
    assert reads.count(path.name) == 0, "C04: the reviewed file was read in the dry mode"


def test_wb2_c05_shopify_and_other_walks_unchanged(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])

    def world():
        return _world(shop=True, other=True)

    reads = _s1_reads(monkeypatch)
    caplog.set_level(logging.INFO)
    ref, _n = _snap(monkeypatch, tmp_path, caplog, world, "c05_ref", s1=None, reads=reads)
    for i, value in enumerate((_truthy()[0], APPLY)):
        got, n = _snap(monkeypatch, tmp_path, caplog, world, "c05_%d" % i, s1=value, reads=reads)
        assert n == 0, "C05: value %d: %d reads of the switch on Shopify and other-host walks" % (i, n)
        same = got == ref
        assert same, "C05: value %d: a Shopify or other-host walk moved" % i


def test_wb2_c06_missing_ambiguous_and_conflict_never_looked_up(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    picks = _picks()
    _file(monkeypatch, tmp_path, spellings=[("velq ondo", FILE_HOUSE), ("velq yarn", FILE_HOUSE)], houses=[FILE_HOUSE])

    def world():
        return _world((A, [_p(A, 1, TITLE_PLAIN), _p(A, 2, TITLE_QUIET, "velq ondo", "velq yarn"),
                           _p(A, 3, picks.h + TAIL, picks.x)]))

    want = {"brand_attr_missing": 1, "brand_attr_ambiguous": 1, "brand_attr_conflict": 1, "brand_attr_wait": 3,
            "no_brand": 3}
    caplog.set_level(logging.INFO)
    ref, _n = _snap(monkeypatch, tmp_path, caplog, world, "c06_ref", s1=None)
    for i, value in enumerate((APPLY, _truthy()[0])):
        got, _n = _snap(monkeypatch, tmp_path, caplog, world, "c06_%d" % i, s1=value)
        for mode in got:
            c = {k: v for k, v in _host(got[mode]["report"], A)["counts"].items() if v}
            r = {k: v for k, v in _host(ref[mode]["report"], A)["counts"].items() if v}
            assert c == r and {k: c.get(k) for k in want} == want, "C06: value %d: the three outcomes moved" % i
            nothing = got[mode]["products"] == []
            assert nothing, "C06: value %d: a waiting product was stored" % i
            none_listed = got[mode]["terms"] == []
            assert none_listed, "C06: value %d: a missing, ambiguous or conflict term was listed" % i


def test_wb2_c07_a_term_with_a_format_or_control_character_still_waits(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    _file(monkeypatch, tmp_path, spellings=[(SPELLING, FILE_HOUSE)], houses=[FILE_HOUSE])
    _common, fw = _walker()
    marked = ("Zorvane" + ZWSP + "Kell", "Zorvane" + LRM + " Kel")
    folds_ok = fw._fold(marked[0]) == fw._fold(FILE_HOUSE) and fw._fold(marked[1]) == fw._fold(SPELLING)
    assert folds_ok, "C07: premise: the marked terms do not fold to the file's house and spelling"

    def world():
        return _world((A, [_p(A, 1, TITLE_PLAIN, marked[0]), _p(A, 2, TITLE_QUIET, marked[1])]))

    caplog.set_level(logging.INFO)
    for i, value in enumerate((APPLY, _truthy()[0])):
        got, _n = _snap(monkeypatch, tmp_path, caplog, world, "c07_%d" % i, s1=value)
        for mode in got:
            c = {k: v for k, v in _host(got[mode]["report"], A)["counts"].items() if v}
            assert (c.get("brand_attr_unresolved"), c.get("brand_attr_wait"), c.get("no_brand")) == (2, 2, 2), (
                "C07: value %d: the marked terms did not wait brand_attr_unresolved" % i)
            nothing = not set(NEW_COUNTS) & set(c) and got[mode]["products"] == []
            assert nothing, "C07: value %d: a marked term was looked up" % i
            assert got[mode]["terms"] == [], "C07: value %d: a marked term was listed" % i
