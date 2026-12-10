"""INC-TYPO2 SIZE-EVIDENCE: a typed size alone as evidence for the misspelling fix, under rule (c)
(spec SPEC_INC-TYPO2.md sections 4 and 6, as amended by MEASURE_INC-TYPO2_v2.md section 9; rulings
ORCH-TYPO2-A and ORCH-TYPO2-C).

THE API THESE ROWS FIX (app/services/typo_correction.py):
  TYPO_SIZE_SWITCH = "ENABLE_TYPO_SIZE_EVIDENCE"   a NEW switch, default off
  typo_size_evidence_enabled()   the house idiom ("true", "1", "yes", "on" after strip().lower()),
                                 read per call, and read only inside rule R3's step 7, when the side
                                 names no listed house, types one size and no concentration.
  Step 7 with that switch on and a size alone: the products holding the near word that state the typed
  size pass (none: nohouse_not_stated). Then rule (c), in its every-landing-row form: at least one typed
  identity word besides the unknown one (c1), and EVERY passing product's core is exactly the typed
  words with the near word in place of the unknown one, none of them one of its own brand words (c2);
  else nohouse_needs_conc_size, today's word. Steps 8 to 10 are unchanged; there is no new outcome word.
  With the switch off the rule is INC-TYPO1 exactly.

THE ROWS (each names the mutant of app/services/typo_correction.py that it fails):
  R1  RED      both on; one more word, a misspelling in capitals and a size the one near product states:
               corrected, the display word in the typed case pattern        M1: the new reader always false
  R2  RED      both on; the same side with a size no passing product states:
               nohouse_not_stated                                          M2: the size filter dropped
  R3  RED      both on; the near word held by two house groups, both stating the size:
               house_ambiguous                                             M3: step 9 skipped after the branch
  R4  RED      both on; the passing product from a marked row (an HTML entity in its name):
               marked_row                                                  M4: the marked-row stop skipped
  R5  RED      both on; the near word is no display word (an accented stored spelling):
               not_display                                                 M5: the display-word stop skipped
  R6  RED      the reader: "true", "1", "yes", "on" in any case and padding on; unset, "false", "0", ""
               off; read per call                                          M6: the idiom narrowed to "true"
  R7  RED      both on; getenv spies on the module's frames: a concentration-and-size side and a
               typed-house side never read the new name, a size-alone side reads it once
                                                                           M7: the switch read before the test
  R8  RED      both on; one unknown word and a size, nothing else:
               nohouse_needs_conc_size                                     M13: (c1) dropped
  R9  RED      both on; two typed words, the landing row holding one more word:
               nohouse_needs_conc_size                                     M14: (c2)(i) dropped
  R10 RED      both on; two typed words, every landing row (two) exact:
               corrected                                                   M15: (c1) made "two other words"
  R11 RED      both on; the typed other word is a brand word of the landing row:
               nohouse_needs_conc_size                                     M16: (c2)(ii) dropped
  R12 RED      both on; an exact landing row and a longer one of the same house, both stating the size:
               nohouse_needs_conc_size                                     M17: the FILTER form
  C1  CONTROL  the main switch on, the new one unset, then "false"; the R1 side:
               nohouse_needs_conc_size                                     M8: the new switch ignored
  C2  CONTROL  both on; a concentration the product does not state (it states none) and a size it states:
               nohouse_not_stated                                          M9: "not concs" dropped
  C3  CONTROL  both on; a concentration only: nohouse_needs_conc_size      M10: a concentration alone accepted
  C4  CONTROL  both on; the bare misspelled name: nohouse_needs_conc_size  M11: "sizes" dropped from the test
  C5  CONTROL  both on; a typed listed house with a size, the product stating no size: corrected through
               the house branch                                            M12: the branch before the house test

RED = fails at the base on an AssertionError only: the reader is reached through getattr inside each row
(never at collection). CONTROL = green at the base and after the unit. Both switches are set per row
inside the test, never taken from the real environment; the module is first imported with both unset
(its import-time load stays off). The rows use their own invented catalogue through the module's
Catalogue (rows of brand, name, concentration, sizes) with one injected listed house; no shop page, no
socket, no database. Every house, line and word here is INVENTED. Pure ASCII, LF: the one accented
stored letter is built with chr().
"""
from __future__ import annotations

import functools
import importlib
import importlib.util
import os
import sys

MOD = "app.services.typo_correction"
READER = "typo_size_evidence_enabled"
MAIN_SWITCH = "ENABLE_TYPO_CORRECTION"
SIZE_SWITCH = "ENABLE_TYPO_SIZE_EVIDENCE"
ON = "true"
ON_SPELLINGS = ("true", "1", "yes", "on", " TRUE ", "Yes", "ON ", " 1")
OFF_SPELLINGS = ("false", "0", "")
#: The one accented stored letter (U+00E8), built so that this file stays ASCII.
E_GRAVE = chr(0xE8)

# ------------------------------------------------------------------ the invented catalogue
# (brand, name, concentration, sizes); the comment names the rows that use the line.
CATALOGUE = (
    ("Orvane", "Velnorith Sarquelle 100ml", None, (100,)),  # R1 R2 R7 C1 C2 C3 C4
    ("Kestune", "Talvoric Dravenna 100ml", None, (100,)),  # R3: one house group
    ("Ombrevar", "Talvoric Dravenna 100ml", None, (100,)),  # R3: another house group
    ("Brisvane &amp; Colmet", "Brisvane &amp; Colmet Garveth Qasirelle 100ml", None, (100,)),  # R4: an entity
    ("Dunmere", "Holvast Selv" + E_GRAVE + "rine 100ml", None, (100,)),  # R5: an accented stored spelling
    ("Pomaret", "Tamberine 100ml", None, (100,)),  # R8: a one-word product
    ("Quilmet", "Morvath Quillane Odrane 100ml", None, (100,)),  # R9: one word more than typed
    ("Valmorin", "Celdrith Brisquelle 100ml", None, (100,)),  # R10: exact
    ("Valmorin", "Celdrith Brisquelle EDT 100ml", "EDT", (100,)),  # R10: exact too (a concentration only)
    ("Pelvorne Quistal", "Pelvorne Castrelle 100ml", None, (100,)),  # R11: a brand word inside the core
    ("Sundrevel", "Faldric Tornelle 100ml", None, (100,)),  # R12: exact
    ("Sundrevel", "Faldric Tornelle Quevane 100ml", None, (100,)),  # R12: longer, same house
    ("Quessane", "Dolvarine", None, ()),  # C5 R7: a listed house; the product states no size
)
#: The invented LISTED house (added to the app's three lists for C5 and R7).
HOUSES = ("Quessane",)

# ------------------------------------------------------------------ the typed sides and their words
TYPED = {
    "r1": "Velnorith SARQUELE 100ml",
    "r2": "Velnorith Sarquele 50ml",
    "r3": "Talvoric Dravena 100ml",
    "r4": "Garveth Qasirele 100ml",
    "r5": "Holvast Selverinne 100ml",
    "r8": "Tamberin 100ml",
    "r9": "Morvath Quilane 100ml",
    "r10": "Celdrith Brisquele 100ml",
    "r11": "Pelvorne Castrele 100ml",
    "r12": "Faldric Tornele 100ml",
    "c1": "Velnorith SARQUELE 100ml",
    "c2": "Velnorith Sarquele EDP 100ml",
    "c3": "Velnorith Sarquele EDP",
    "c4": "Velnorith Sarquele",
    "c5": "Quessane Dolvarin 100ml",
}
EXPECT = {
    "r1": ("corrected", "Velnorith SARQUELLE 100ml"),
    "r2": ("nohouse_not_stated", None),
    "r3": ("house_ambiguous", None),
    "r4": ("marked_row", None),
    "r5": ("not_display", None),
    "r8": ("nohouse_needs_conc_size", None),
    "r9": ("nohouse_needs_conc_size", None),
    "r10": ("corrected", "Celdrith Brisquelle 100ml"),
    "r11": ("nohouse_needs_conc_size", None),
    "r12": ("nohouse_needs_conc_size", None),
    "c1": ("nohouse_needs_conc_size", None),
    "c2": ("nohouse_not_stated", None),
    "c3": ("nohouse_needs_conc_size", None),
    "c4": ("nohouse_needs_conc_size", None),
    "c5": ("corrected", "Quessane Dolvarine 100ml"),
}
#: R7: (label, typed side, how many times the module reads the new name for it).
R7_SIDES = (
    ("conc_and_size", TYPED["c2"], 0),
    ("typed_house", TYPED["c5"], 0),
    ("size_alone", TYPED["r1"], 1),
)


# ------------------------------------------------------------------ helpers
def _switches(monkeypatch, main, size):
    """Both switches, set inside the row (None: unset)."""
    for name, value in ((MAIN_SWITCH, main), (SIZE_SWITCH, size)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


def _mod():
    try:
        spec = importlib.util.find_spec(MOD)
    except (ImportError, ValueError):
        spec = None
    assert spec is not None, "app/services/typo_correction.py is absent (INC-TYPO1)"
    return importlib.import_module(MOD)


def _start(monkeypatch, main, size):
    """The module, imported with both switches unset (no import-time load), then the row's switches."""
    _switches(monkeypatch, None, None)
    mod = _mod()
    _switches(monkeypatch, main, size)
    return mod


def _reader(mod):
    """The RED assertion: the new reader exists (at the base: an AssertionError here)."""
    fn = getattr(mod, READER, None)
    assert callable(fn), "typo_correction.typo_size_evidence_enabled is absent (INC-TYPO2 not built)"
    return fn


@functools.lru_cache(maxsize=None)
def _cat():
    mod = _mod()
    assert hasattr(mod, "Catalogue"), "typo_correction.Catalogue is absent"
    return mod.Catalogue(CATALOGUE, extra_houses=HOUSES)


def _correct(text):
    got = _cat().correct(text)
    assert isinstance(got, tuple) and len(got) == 2, got
    return tuple(got)


def _row(monkeypatch, key, red, main=ON, size=ON):
    mod = _start(monkeypatch, main, size)
    if red:
        _reader(mod)
    got = _correct(TYPED[key])
    assert got == EXPECT[key], (key, got)


def _getenv_spy(monkeypatch):
    """The os.getenv names the module itself reads (its frame the direct caller), in order."""
    seen = []
    real = os.getenv

    def _getenv(key, default=None):
        if sys._getframe(1).f_globals.get("__name__") == MOD:
            seen.append(key)
        return real(key, default)

    monkeypatch.setattr(os, "getenv", _getenv)
    return seen


# ======================================================================= RED rows
def test_inc_typo2_r1_size_alone_corrects_in_the_typed_case(monkeypatch):
    """R1 (M1: the new reader always false): one more word, a misspelling in capitals and a size the one
    near product states: corrected, the display word in the typed case pattern."""
    _row(monkeypatch, "r1", red=True)


def test_inc_typo2_r2_size_no_passing_product_states(monkeypatch):
    """R2 (M2: the size filter dropped in the new branch): a size no passing product states: nohouse_not_stated."""
    _row(monkeypatch, "r2", red=True)


def test_inc_typo2_r3_two_house_groups_state_the_size(monkeypatch):
    """R3 (M3: step 9 skipped after the new branch): the near word of two house groups, both stating the
    size, both exact: house_ambiguous."""
    _row(monkeypatch, "r3", red=True)


def test_inc_typo2_r4_marked_row_stops_it(monkeypatch):
    """R4 (M4: the marked-row stop skipped after the new branch): the passing product comes from a row
    whose name holds an HTML entity: marked_row."""
    _row(monkeypatch, "r4", red=True)


def test_inc_typo2_r5_no_display_word_stops_it(monkeypatch):
    """R5 (M5: the display-word stop skipped after the new branch): the near word is stored with an accent,
    so it is no plain display word: not_display."""
    _row(monkeypatch, "r5", red=True)


def test_inc_typo2_r6_reader_house_idiom_read_per_call(monkeypatch):
    """R6 (M6: the idiom narrowed to "true"): "true", "1", "yes", "on" in any case and padding are on;
    unset, "false", "0" and "" are off; every call reads the switch again."""
    mod = _start(monkeypatch, ON, None)
    reader = _reader(mod)
    assert reader() is False, "unset"
    for value in ON_SPELLINGS:
        monkeypatch.setenv(SIZE_SWITCH, value)
        assert reader() is True, repr(value)
    for value in OFF_SPELLINGS:
        monkeypatch.setenv(SIZE_SWITCH, value)
        assert reader() is False, repr(value)
    monkeypatch.setenv(SIZE_SWITCH, ON)
    assert reader() is True, "on again"
    monkeypatch.delenv(SIZE_SWITCH, raising=False)
    assert reader() is False, "unset again"


def test_inc_typo2_r7_new_switch_read_only_for_a_size_alone(monkeypatch):
    """R7 (M7: the new switch read before `sizes and not concs`): a concentration-and-size side and a
    typed-house side never read the new name; a size-alone side reads it once."""
    mod = _start(monkeypatch, ON, ON)
    _reader(mod)
    cat = _cat()
    seen = _getenv_spy(monkeypatch)
    for label, text, reads in R7_SIDES:
        del seen[:]
        cat.correct(text)
        assert seen.count(SIZE_SWITCH) == reads, (label, seen)


def test_inc_typo2_r8_one_word_and_a_size_is_never_corrected(monkeypatch):
    """R8 (M13: (c1) dropped): one unknown word and a size, nothing else, though the one landing row is
    that word alone: nohouse_needs_conc_size."""
    _row(monkeypatch, "r8", red=True)


def test_inc_typo2_r9_landing_row_with_one_more_word(monkeypatch):
    """R9 (M14: (c2)(i) dropped): two typed words, the landing row holding one word more: nohouse_needs_conc_size."""
    _row(monkeypatch, "r9", red=True)


def test_inc_typo2_r10_every_landing_row_exact_corrects(monkeypatch):
    """R10 (M15: (c1) made "two other words"): two typed words, both landing rows exact: corrected."""
    _row(monkeypatch, "r10", red=True)


def test_inc_typo2_r11_typed_word_is_a_brand_word(monkeypatch):
    """R11 (M16: (c2)(ii) dropped): the typed other word is a brand word of the landing row, whose core is
    otherwise exact: nohouse_needs_conc_size."""
    _row(monkeypatch, "r11", red=True)


def test_inc_typo2_r12_longer_sibling_stops_it(monkeypatch):
    """R12 (M17: the FILTER form): an exact landing row and a longer one of the same house, both stating
    the size: nohouse_needs_conc_size."""
    _row(monkeypatch, "r12", red=True)


# ======================================================================= CONTROL rows
def test_inc_typo2_c1_new_switch_unset_or_false_is_inc_typo1(monkeypatch):
    """C1 (M8: the new switch ignored, the branch always on): the main switch on, the new one unset, then
    "false"; the R1 side: nohouse_needs_conc_size (INC-TYPO1's size-only rows)."""
    for size in (None, "false"):
        _start(monkeypatch, ON, size)
        got = _correct(TYPED["c1"])
        assert got == EXPECT["c1"], ("c1", size, got)


def test_inc_typo2_c2_concentration_not_stated_with_a_stated_size(monkeypatch):
    """C2 (M9: "not concs" dropped): a concentration the product does not state (it states none) and a size
    it states: nohouse_not_stated, as today."""
    _row(monkeypatch, "c2", red=False)


def test_inc_typo2_c3_concentration_only(monkeypatch):
    """C3 (M10: a concentration alone accepted as evidence too): nohouse_needs_conc_size."""
    _row(monkeypatch, "c3", red=False)


def test_inc_typo2_c4_bare_misspelled_name(monkeypatch):
    """C4 (M11: `sizes` dropped from the branch test): no size and no concentration: nohouse_needs_conc_size."""
    _row(monkeypatch, "c4", red=False)


def test_inc_typo2_c5_typed_listed_house_with_a_size(monkeypatch):
    """C5 (M12: the new branch put before the house test): a typed listed house with a size, the product
    stating no size: corrected through the house branch, as today."""
    _row(monkeypatch, "c5", red=False)
