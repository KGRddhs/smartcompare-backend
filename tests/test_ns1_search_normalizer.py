"""Frozen rows for the search normaliser module (a pure module with no caller).

The module is a separate search form for names: the shared normaliser of the
category gate is never changed; this module only adds to it. 30 rows describe
the module and fail while it is missing; three pins pass before and after it:
the shared normaliser's output over the lexicon, its handling of the six code
points this module folds, and that nothing in app/ or scripts/ imports the
module. Arabic text is built from code points so the source stays ASCII.
"""
import hashlib
import importlib
import json
import re
from pathlib import Path

import pytest

from app.services import category_gate as cg

ROOT = Path(__file__).resolve().parents[1]
MODULE = "app.services.search_normalizer"
# The shared normaliser over every string of data/fragrance_lexicon.json, read at
# main b8966ace: sorted strings, each normalised and joined by spaces, one per line.
LEXICON_FOLD_SHA256 = "eab4160ab4cf7f44e440d110e0264a5db50734de72240fe09d5132d8ff9a8ad4"


def _mod():
    return importlib.import_module(MODULE)


def A(*cps):
    return "".join(chr(cp) for cp in cps)


# Arabic letters used below
SEEN, SAD, HAMZA_WAW, WAW, ALEF, LAM, DHAL, HAMZA_YA, YA, BA = (
    0x0633, 0x0635, 0x0624, 0x0648, 0x0627, 0x0644, 0x0630, 0x0626, 0x064A, 0x0628)
MIM, HAMZA, AIN, DAL, P_YA, SHEEN, P_KAF, KAF, WASLA, HAMZA_ABOVE = (
    0x0645, 0x0621, 0x0639, 0x062F, 0x06CC, 0x0634, 0x06A9, 0x0643, 0x0671, 0x0654)
KHA, RA, TA_MARBUTA, HA, TAH, FA, NOON, ALEF_MAQSURA = (
    0x062E, 0x0631, 0x0629, 0x0647, 0x0637, 0x0641, 0x0646, 0x0649)

KHAMRA = A(KHA, MIM, RA, TA_MARBUTA)            # the Arabic for Khamrah
LATTAFA = A(LAM, TAH, ALEF, FA, TA_MARBUTA)      # the Arabic for Lattafa
OUD = A(AIN, WAW, DAL)                           # the Arabic for oud
MIN = A(MIM, NOON)                               # the Arabic "by" (literally "from")

# The Arabic (101) layout, unshifted keys: key -> the letters it types.
FORWARD = {
    "q": (0x0636,), "w": (0x0635,), "e": (0x062B,), "r": (0x0642,), "t": (0x0641,),
    "y": (0x063A,), "u": (0x0639,), "i": (0x0647,), "o": (0x062E,), "p": (0x062D,),
    "[": (0x062C,), "]": (0x062F,),
    "a": (0x0634,), "s": (0x0633,), "d": (0x064A,), "f": (0x0628,), "g": (0x0644,),
    "h": (0x0627,), "j": (0x062A,), "k": (0x0646,), "l": (0x0645,), ";": (0x0643,),
    "'": (0x0637,),
    "z": (0x0626,), "x": (0x0621,), "c": (0x0624,), "v": (0x0631,), "b": (0x0644, 0x0627),
    "n": (0x0649,), "m": (0x0629,), ",": (0x0648,), ".": (0x0632,), "/": (0x0638,),
    "`": (0x0630,),
}


# ---------------------------------------------------------------------------
# the search form: the shared normaliser plus six folds
# ---------------------------------------------------------------------------
def test_ns1_r01_hamza_on_waw_folds_to_waw():
    assert _mod().search_tokens(A(SEEN, HAMZA_WAW, ALEF, LAM)) == [A(SEEN, WAW, ALEF, LAM)]


def test_ns1_r02_hamza_on_ya_folds_to_ya():
    assert _mod().search_tokens(A(DHAL, HAMZA_YA, BA)) == [A(DHAL, YA, BA)]


def test_ns1_r03_lone_hamza_is_dropped():
    assert _mod().search_tokens(A(MIM, SEEN, ALEF, HAMZA)) == [A(MIM, SEEN, ALEF)]


def test_ns1_r04_persian_ya_folds_to_arabic_ya():
    assert _mod().search_tokens(A(AIN, BA, DAL, P_YA)) == [A(AIN, BA, DAL, YA)]


def test_ns1_r05_persian_kaf_folds_to_arabic_kaf():
    assert _mod().search_tokens(A(MIM, SHEEN, P_KAF)) == [A(MIM, SHEEN, KAF)]


def test_ns1_r06_alef_wasla_folds_and_the_article_goes():
    assert _mod().search_tokens(A(WASLA, LAM) + OUD) == [OUD]


def test_ns1_r07_decomposed_hamza_folds_like_the_composed_form():
    assert _mod().search_tokens(A(SEEN, WAW, HAMZA_ABOVE, ALEF, LAM)) == [A(SEEN, WAW, ALEF, LAM)]


def test_ns1_r08_a_token_of_lone_hamza_disappears():
    assert _mod().search_tokens(A(HAMZA) + " " + OUD) == [OUD]


def test_ns1_r09_the_search_form_is_idempotent():
    m = _mod()
    for text in (A(SEEN, HAMZA_WAW, ALEF, LAM) + " " + A(DHAL, HAMZA_YA, BA),
                 "Dior Sauvage EDP 100ml", A(WASLA, LAM) + OUD, A(MIM, SEEN, ALEF, HAMZA) + " x",
                 KHAMRA + " " + MIN + " " + LATTAFA):
        once = m.search_tokens(text)
        assert m.search_tokens(" ".join(once)) == once, text


def test_ns1_r10_without_the_six_code_points_it_equals_the_shared_normaliser():
    m = _mod()
    for text in ("Dior Sauvage EDP 100ml", "Lattafa Khamrah", "Herm" + chr(0xE8) + "s", KHAMRA,
                 A(AIN, TAH, RA) + " " + A(ALEF, LAM) + OUD, LATTAFA + " 100"):
        assert m.search_tokens(text) == cg.normalize(text), text


# ---------------------------------------------------------------------------
# the keyboard swap (a candidate, never a decision)
# ---------------------------------------------------------------------------
def test_ns1_r11_latin_keys_typed_for_arabic():
    assert _mod().keyboard_swap("olvm") == KHAMRA


def test_ns1_r12_arabic_letters_typed_for_latin_keys():
    assert _mod().keyboard_swap(KHAMRA) == "olvm"


def test_ns1_r13_every_unshifted_key_forward():
    m = _mod()
    for key, cps in FORWARD.items():
        assert m.keyboard_swap(key) == A(*cps), key


def test_ns1_r14_every_single_letter_back_to_its_key():
    m = _mod()
    for key, cps in FORWARD.items():
        if len(cps) == 1:
            assert m.keyboard_swap(A(*cps)) == key, key


def test_ns1_r15_the_lam_alef_key():
    m = _mod()
    assert m.keyboard_swap("b") == A(LAM, ALEF)
    assert m.keyboard_swap(A(LAM, ALEF)) == "gh"


def test_ns1_r16_mixed_scripts_give_no_swap():
    assert _mod().keyboard_swap("olvm " + KHAMRA) is None


def test_ns1_r17_digits_and_spaces_pass_through():
    assert _mod().keyboard_swap("olvm 100") == KHAMRA + " 100"


def test_ns1_r18_upper_case_latin_is_lowered_first():
    assert _mod().keyboard_swap("OLVM") == KHAMRA


def test_ns1_r19_no_letter_gives_no_swap():
    m = _mod()
    for value in ("123", "", "   ", None, 7, "olvm-x"):
        assert m.keyboard_swap(value) is None, repr(value)


# ---------------------------------------------------------------------------
# the Arabic "by" (a split candidate)
# ---------------------------------------------------------------------------
def test_ns1_r20_product_by_house():
    assert _mod().by_split(KHAMRA + " " + MIN + " " + LATTAFA) == (KHAMRA, LATTAFA)


def test_ns1_r21_a_word_holding_those_letters_is_not_split():
    m = _mod()
    assert m.by_split(KHAMRA + " " + A(YA, MIM, NOON)) is None
    assert m.by_split(A(MIM, NOON, ALEF_MAQSURA)) is None


def test_ns1_r22_two_standalone_bys_give_no_split():
    assert _mod().by_split(KHAMRA + " " + MIN + " " + LATTAFA + " " + MIN + " " + OUD) is None


def test_ns1_r23_a_by_at_either_end_gives_no_split():
    m = _mod()
    assert m.by_split(MIN + " " + LATTAFA) is None
    assert m.by_split(KHAMRA + " " + MIN) is None


def test_ns1_r24_the_parts_come_back_as_typed():
    m = _mod()
    assert m.by_split("Khamrah  " + MIN + "  Lattafa") == ("Khamrah", "Lattafa")
    assert m.by_split(None) is None


# ---------------------------------------------------------------------------
# the consonant skeleton (a candidate key only)
# ---------------------------------------------------------------------------
def test_ns1_r25_latin_vowels_drop():
    assert _mod().skeleton("khamrah") == "khmrh"


def test_ns1_r26_a_first_vowel_stays():
    assert _mod().skeleton("oud") == "od"


def test_ns1_r27_arabic_long_vowels_drop():
    assert _mod().skeleton(LATTAFA) == A(LAM, TAH, FA, HA)


def test_ns1_r28_arabic_waw_and_ya_drop_after_the_first_letter():
    m = _mod()
    assert m.skeleton(OUD) == A(AIN, DAL)
    assert m.skeleton(A(AIN, BA, YA, RA)) == A(AIN, BA, RA)


def test_ns1_r29_no_letter_gives_an_empty_key():
    m = _mod()
    for value in ("!!", "", None):
        assert m.skeleton(value) == "", repr(value)


def test_ns1_r30_tokens_join_and_digits_stay():
    m = _mod()
    assert m.skeleton("Khamrah Lattafa") == "khmrh lttf"
    assert m.skeleton("oud 100") == "od 100"


# ---------------------------------------------------------------------------
# pins (pass with or without the module)
# ---------------------------------------------------------------------------
def _lexicon_strings():
    data = json.loads((ROOT / "data" / "fragrance_lexicon.json").read_text(encoding="utf-8"))
    out = []

    def walk(node):
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            for key, value in node.items():
                if key != "version":
                    walk(value)

    walk(data)
    return out


def test_ns1_p1_the_shared_normaliser_over_the_lexicon_is_unchanged():
    blob = "\n".join(" ".join(cg.normalize(s)) for s in sorted(_lexicon_strings()))
    assert hashlib.sha256(blob.encode("utf-8")).hexdigest() == LEXICON_FOLD_SHA256


@pytest.mark.parametrize("cp", [HAMZA_WAW, HAMZA_YA, HAMZA, P_YA, P_KAF, WASLA])
def test_ns1_p2_the_shared_normaliser_keeps_the_six_code_points(cp):
    assert cg.normalize("x" + chr(cp) + "y") == ["x" + chr(cp) + "y"]


def test_ns1_p3_nothing_in_app_or_scripts_imports_the_module():
    own = ROOT / "app" / "services" / "search_normalizer.py"
    pattern = re.compile(r"\bsearch_normalizer\b")
    hits = []
    for folder in ("app", "scripts"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            if path.resolve() == own.resolve():
                continue
            if pattern.search(path.read_text(encoding="utf-8", errors="replace")):
                hits.append(str(path.relative_to(ROOT)))
    assert hits == []
