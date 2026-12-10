"""CK2a, the cleaner: the module rows of spec CK2a (version 4, section 4).

Rows r01-r28, r42, p1 and p2 describe app/services/kb_text_clean.py, a pure
standard-library module: display_text, key_text, changes, ENTITY_PATTERN, CHANGE_KINDS, MAX_PASSES.

Rules of this file. Every row imports the module inside the test through ``_ktc()``, which turns a
missing module into an AssertionError naming it and lets every other error through, so the file
collects at base and every row fails there on its own, on that AssertionError only. Every fixture is
INVENTED: made-up words such as "Testhouse &amp; Sons" and "Musk&paradise". r02 reads the R1a title
from the repository's own golden file at run time and never prints it. Arabic and every other special
text is built from code points or escapes, so this source stays ASCII. A failure message names a row,
a field, a position or a count, never a title or a brand.
"""
import ast
import importlib
import importlib.util
import json
import os
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = "app.services.kb_text_clean"
MODULE_REL = "app/services/kb_text_clean.py"
GOLDEN = ROOT / "tests" / "data" / "golden_identity_r1a.json"
KINDS = ("entity", "entity_unknown", "entity_invalid", "line_break", "control", "format", "space", "nfc")
EN_DASH = "\U00002013"

# Arabic code points used below
BEH, FATHA, SHADDA, ALEF, HAMZA_ABOVE, ALEF_HAMZA, MEEM, LAM = (
    0x0628, 0x064E, 0x0651, 0x0627, 0x0654, 0x0623, 0x0645, 0x0644)

#: r20: key_text's NFKC list of spec 3.4 (raw, keyed); the last is an Arabic presentation form
NFKC_LIST = (("\U0000ff21\U0000ff11", "a1"), ("\U0000fb01", "fi"), ("\U00003396", "ml"), ("\U000000b2", "2"),
             ("\U000000df", "ss"), ("\U000000b5", "\U000003bc"), ("\U00002113", "l"), ("\U00002161", "ii"),
             ("\U000000bd", "1\U000020442"), ("\U00002460", "1"), ("\U0000fe8d", "\U00000627"))
#: r27: the brand forms of 0a (each displays "Testhouse & Sons")
BRAND_FORMS = ("Testhouse &AMP; Sons", "Testhouse &#38; Sons", "Testhouse &#0038; Sons", "Testhouse &#x26; Sons",
               "Testhouse &amp;amp; Sons", "Testhouse &#38;amp; Sons", "Testhouse &#x26;amp; Sons",
               "Testhouse &AMP;amp; Sons")
#: p1: words the module's text may not hold, in any case (spec 3.1, p1)
P1_WORDS = ("kb_seed_common", "seed_kb_batch", "seed_kb_brands_wikidata", "cron_feed_walker", "cron_pdp_discovery",
            "kb_", "search_normalizer", "category_gate", "robots", "salla", "zid", "shopify", "woo",
            "qaren" + "bot", "named" + "_agent", chr(64), "claude" + "-", "gpt" + "-")
P1_IMPORTS = {"__future__", "html", "html.entities", "re", "unicodedata", "typing"}


def A(*cps):
    return "".join(chr(cp) for cp in cps)


#: r07's list: the inputs of the rows r01 to r28 of this file (r02's title is added at run time), then
#: the seven nested forms of r25.
R25_LIST = (
    "A &amp; B", "&amp;#8211;", "&amp;amp;#8211;",
    "Musk&paradise", "Oud&regal", "Love&nothing", "Noir&shy", "Q&G", "R&D", "Testhouse&Grove",
    "A &amp;para", "&paradise;", "&notit;", "&amp;paradise;",
    "A&#1;B", "A&#0;B", "A&#xD800;B", "&#1;", "&#0;", "&#xD800;", "&#X41;",
    "A\nB", "A\r\nB", "A\x0bB", "A\x0cB", "A\x1cB", "A\x85B", "A\U00002028B", "A\U00002029B",
    "A\x00B", "A\x7fB", "A\tB",
    "A\U0000200bB", "A\U000000adB", "A\U0000feffB", "A\U0000202eB", "A\U0000200fB", "A\U00002066B", "A\U0000d800B",
    "Musk&it;",
    "A\U0000200cB\U0000200dC", "  A \t  B\U000000a0\U000000a0C  ", "A\U000000a0B",
    "e\U00000301", A(BEH, FATHA), A(ALEF, HAMZA_ABOVE), A(BEH, SHADDA, FATHA),
    A(0x0661, 0x0660, 0x0660), "100 ml", "50 ML", A(MEEM, LAM), "Rose\U00002122",
    "Quel\U000000dfan ROSE", "\U000000df",
) + tuple(raw for raw, _ in NFKC_LIST) + (
    A(0x0661, 0x0662, 0x0663), "Rose\U00002122 Musk\U000000ae Oud\U000000a9", "\U0000fe70x",
    "plain", "Testhouse &amp; Sons",
) + BRAND_FORMS + (
    "&#x80;", "&#150;",
    "Testhouse &#38;amp; Sons", "&#x26;amp;", "&AMP;amp;", "&#38;copy; 2024", "&amp;amp;amp;#8211;",
    "&am\U000000adp;", "&amp\U0000037e",
)


def _ktc():
    """The cleaner module, imported inside the row (LW1): a missing module is an AssertionError
    naming it; every other error goes through."""
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, "app/services/kb_text_clean.py is missing (CK2a not built)"
    return importlib.import_module(MODULE)


def _repo_bytes(rel):
    """A repository file's bytes; CRLF folded to LF only on a Windows checkout."""
    data = (ROOT / rel).read_bytes()
    return data.replace(b"\r\n", b"\n") if os.name == "nt" else data


def _r1a_title():
    """The R1a title of tests/data/golden_identity_r1a.json:449 (a "text" entry), read, never printed."""
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    entry = json.loads("{" + lines[448].strip().rstrip(",") + "}")
    return entry.get("text", "")


def _r25_list():
    return list(R25_LIST) + [_r1a_title()]


# ---------------------------------------------------------------------------
# display_text: entities (rules 2 and 8)
# ---------------------------------------------------------------------------

def test_ck2a_r01_named_reference_decoded():
    assert _ktc().display_text("A &amp; B") == "A & B"


def test_ck2a_r02_r1a_title_numeric_reference():
    ktc = _ktc()
    title = _r1a_title()
    held = "&#8211;" in title
    assert held, "r02: line 449 of the golden file holds no &#8211;"
    ok = ktc.display_text(title) == title.replace("&#8211;", EN_DASH)
    assert ok, "r02: the R1a title's &#8211; is not U+2013, or another character changed"


def test_ck2a_r03_escaped_numeric_reference():
    assert _ktc().display_text("&amp;#8211;") == EN_DASH


def test_ck2a_r04_two_levels_three_passes():
    assert _ktc().display_text("&amp;amp;#8211;") == EN_DASH


def test_ck2a_r05_ampersand_words_left_as_written():
    ktc = _ktc()
    texts = ("Musk&paradise", "Oud&regal", "Love&nothing", "Noir&shy", "Q&G", "R&D", "Testhouse&Grove")
    for i, text in enumerate(texts):
        assert ktc.display_text(text) == text, "r05: text %d changed" % i


def test_ck2a_r06_no_named_reference_without_its_semicolon():
    assert _ktc().display_text("A &amp;para") == "A &para"


def test_ck2a_r07_unknown_names_left_as_written():
    ktc = _ktc()
    assert ktc.display_text("&paradise;") == "&paradise;"
    assert ktc.display_text("&notit;") == "&notit;"
    assert ktc.display_text("&amp;paradise;") == "&paradise;"
    assert ktc.changes("&amp;paradise;") == frozenset({"entity", "entity_unknown"})
    bad = [i for i, text in enumerate(_r25_list())
           if re.search(ktc.ENTITY_PATTERN, ktc.display_text(text)) and "entity_unknown" not in ktc.changes(text)]
    assert bad == [], "r07: a reference left without entity_unknown at list positions %s" % bad


def test_ck2a_r08_invalid_numeric_references_removed():
    ktc = _ktc()
    for ref in ("&#1;", "&#0;", "&#xD800;"):
        assert ktc.display_text("A" + ref + "B") == "AB", "r08: %s is not removed" % ref
        assert ktc.changes(ref) == frozenset({"entity_invalid"}), "r08: the kinds of %s" % ref


def test_ck2a_r09_uppercase_hex_reference_not_decoded():
    assert _ktc().display_text("&#X41;") == "&#X41;"


def test_ck2a_r28_cp1252_remap_kept():
    ktc = _ktc()
    assert ktc.display_text("&#x80;") == "\U000020ac"
    assert ktc.display_text("&#150;") == EN_DASH


def test_ck2a_r42_the_fixed_cap():
    ktc = _ktc()
    assert ktc.MAX_PASSES == 260, "r42: MAX_PASSES is not 260"
    nest = "&" + "amp;" * 1000
    out = ktc.display_text(nest)
    ok = out == "&" + "amp;" * 740
    assert ok, "r42: %d code points, not the text of the 260th pass (2961)" % len(out)
    assert ktc.changes(nest) == frozenset({"entity"}), "r42: the kinds of the nest"


# ---------------------------------------------------------------------------
# display_text: line breaks, controls, format characters, white space, NFC (rules 3 to 7)
# ---------------------------------------------------------------------------

def test_ck2a_r10_each_line_break_one_space():
    ktc = _ktc()
    for brk in ("\n", "\r\n", "\x0b", "\x0c", "\x1c", "\x85", "\U00002028", "\U00002029"):
        assert ktc.display_text("A" + brk + "B") == "A B", "r10: line break %r" % brk


def test_ck2a_r11_controls_removed_tab_a_space():
    ktc = _ktc()
    assert ktc.display_text("A\x00B") == "AB"
    assert ktc.display_text("A\x7fB") == "AB"
    assert ktc.display_text("A\tB") == "A B"


def test_ck2a_r12_format_characters():
    ktc = _ktc()
    assert ktc.display_text("A\U0000200bB") == "A B"
    for ch in ("\U000000ad", "\U0000feff", "\U0000202e", "\U0000200f", "\U00002066", "\U0000d800"):
        assert ktc.display_text("A" + ch + "B") == "AB", "r12: U+%04X is not removed" % ord(ch)
    assert ktc.display_text("Musk&it;") == "Musk"
    assert ktc.changes("Musk&it;") == frozenset({"entity", "format"})


def test_ck2a_r13_joiners_kept_in_display_removed_in_key():
    ktc = _ktc()
    text = "A\U0000200cB\U0000200dC"
    assert ktc.display_text(text) == text
    assert ktc.key_text(text) == "abc"


def test_ck2a_r14_white_space_runs_one_space():
    ktc = _ktc()
    assert ktc.display_text("  A \t  B\U000000a0\U000000a0C  ") == "A B C"
    assert ktc.display_text("A\U000000a0B") == "A B"


def test_ck2a_r15_nfc():
    ktc = _ktc()
    assert ktc.display_text("e\U00000301") == "\U000000e9"
    assert ktc.display_text(A(BEH, FATHA)) == A(BEH, FATHA)


def test_ck2a_r16_nfc_composes_the_hamza_alef():
    assert _ktc().display_text(A(ALEF, HAMZA_ABOVE)) == A(ALEF_HAMZA)


def test_ck2a_r17_nfc_reorders_shadda_and_fatha():
    assert _ktc().display_text(A(BEH, SHADDA, FATHA)) == A(BEH, FATHA, SHADDA)


def test_ck2a_r18_display_keeps_digits_units_and_signs():
    ktc = _ktc()
    for i, text in enumerate((A(0x0661, 0x0660, 0x0660), "100 ml", "50 ML", A(MEEM, LAM), "Rose\U00002122")):
        assert ktc.display_text(text) == text, "r18: text %d changed" % i


# ---------------------------------------------------------------------------
# key_text (spec 3.4)
# ---------------------------------------------------------------------------

def test_ck2a_r19_key_casefold():
    ktc = _ktc()
    assert ktc.key_text("Quel\U000000dfan ROSE") == "quelssan rose"
    assert ktc.key_text("\U000000df") == "ss"


def test_ck2a_r20_key_nfkc_list():
    ktc = _ktc()
    for raw, keyed in NFKC_LIST:
        assert ktc.key_text(raw) == keyed, "r20: U+%04X" % ord(raw[0])


def test_ck2a_r21_key_keeps_arabic_indic_digits():
    assert _ktc().key_text(A(0x0661, 0x0662, 0x0663)) == A(0x0661, 0x0662, 0x0663)


def test_ck2a_r22_key_drops_the_trademark_signs():
    ktc = _ktc()
    assert ktc.key_text("Rose\U00002122 Musk\U000000ae Oud\U000000a9") == "rose musk oud"
    assert "tm" not in ktc.key_text("Rose\U00002122")


def test_ck2a_r23_key_no_leading_space_no_lone_haraka():
    ktc = _ktc()
    got = ktc.key_text("\U0000fe70x")
    assert not got.startswith(" "), "r23: a leading space"
    assert not (got and unicodedata.category(got[0])[0] == "M"), "r23: a lone haraka"
    assert got == "x"


# ---------------------------------------------------------------------------
# changes(), the brand (0a), the seam
# ---------------------------------------------------------------------------

def test_ck2a_r24_changes_per_input_and_non_str():
    ktc = _ktc()
    for value in (None, 0, 1.5, b"A &amp; B", ["A &amp; B"], {"A": 1}, object(), ""):
        assert ktc.display_text(value) == "", "r24: display_text of a %s" % type(value).__name__
        assert ktc.key_text(value) == "", "r24: key_text of a %s" % type(value).__name__
        assert ktc.changes(value) == frozenset(), "r24: changes of a %s" % type(value).__name__
    first = ktc.changes("A &amp; B")
    assert isinstance(first, frozenset) and first, "r24: no kinds for a text that changes"
    assert ktc.changes("plain") == frozenset(), "r24: kinds carried over to the next input"


def test_ck2a_r25_idempotence_over_the_fixed_list():
    ktc = _ktc()
    texts = _r25_list()
    nested = (("Testhouse &#38;amp; Sons", "Testhouse & Sons"), ("&#x26;amp;", "&"), ("&AMP;amp;", "&"),
              ("&#38;copy; 2024", "\U000000a9 2024"), ("&amp;amp;amp;#8211;", EN_DASH),
              ("&am\U000000adp;", "&"), ("&amp\U0000037e", "&"))
    key_forms = ("Testhouse \U0000ff06amp\U0000ff1b Sons", "Testhouse &amp\U0000fe54 Sons",
                 "Testhouse &am\U0000200dp; Sons")
    keyed = texts + list(key_forms)
    over = [i for i, text in enumerate(keyed) if len(text) > 258]
    assert over == [], "r25: inputs over the 258-code-point bound at positions %s" % over
    moved = [i for i, text in enumerate(texts) if ktc.display_text(ktc.display_text(text)) != ktc.display_text(text)]
    assert moved == [], "r25: display_text is not idempotent at list positions %s" % moved
    for i, (text, decoded) in enumerate(nested):
        assert ktc.display_text(text) == decoded, "r25: nested form %d is not fully decoded in one call" % i
    moved = [i for i, text in enumerate(keyed) if ktc.key_text(ktc.key_text(text)) != ktc.key_text(text)]
    assert moved == [], "r25: key_text is not idempotent at positions %s" % moved
    for i, text in enumerate(key_forms):
        assert ktc.key_text(text) == "testhouse & sons", "r25: key form %d" % i


def test_ck2a_r26_brand_entity_0a():
    ktc = _ktc()
    assert ktc.display_text("Testhouse &amp; Sons") == "Testhouse & Sons"
    assert ktc.changes("Testhouse &amp; Sons") == frozenset({"entity"})


def test_ck2a_r27_brand_forms():
    ktc = _ktc()
    for i, form in enumerate(BRAND_FORMS):
        assert ktc.display_text(form) == "Testhouse & Sons", "r27: form %d" % i
        assert ktc.key_text(form) == "testhouse & sons", "r27: the key of form %d" % i


def test_ck2a_p1_module_text_and_imports():
    _ktc()
    raw = _repo_bytes(MODULE_REL)
    assert all(b < 128 for b in raw), "p1: a non-ASCII byte"
    assert b"\r" not in raw, "p1: a CR byte"
    text = raw.decode("ascii")
    low = text.lower()
    hits = [i for i, word in enumerate(P1_WORDS) if word in low]
    assert hits == [], "p1: forbidden words at positions %s of P1_WORDS" % hits
    tree = ast.parse(text)
    imports, opens = set(), []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module or "")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
            opens.append(node.lineno)
    assert imports <= P1_IMPORTS, "p1: imports outside spec 3.1: %s" % sorted(imports - P1_IMPORTS)
    assert opens == [], "p1: open() at lines %s" % opens


def test_ck2a_p2_pattern_equals_ck1_and_the_kinds():
    ktc = _ktc()
    kb_baseline = importlib.import_module("scripts.kb_baseline")
    assert ktc.ENTITY_PATTERN == kb_baseline.ENTITY.pattern, "p2: ENTITY_PATTERN is not CK1's ENTITY"
    assert ktc.CHANGE_KINDS == KINDS, "p2: CHANGE_KINDS is not the tuple of spec 3.2"
