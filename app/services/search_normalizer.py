"""A separate search form for names (pure, no caller yet).

search_tokens is the shared category-gate normaliser with six more Arabic letter
folds applied first: hamza on waw to waw, hamza on ya to ya, Persian ya to ya,
Persian kaf to kaf, alef wasla to alef, and a lone hamza dropped. keyboard_swap
reads text typed on the wrong keyboard layout (the Arabic 101 layout, unshifted
keys, both ways). by_split reads the Arabic word for "by" between a product and
its house. skeleton gives a consonant key per token. The swap, the split and the
skeleton are candidates for a caller to try, never a decision.

category_gate.normalize is never changed here; this module only adds to it. It
reads no environment, makes no request and writes no log. Nothing in app/ or
scripts/ imports it yet: name search and the resolver will, each behind its own
switch. Arabic text is built from code points so the source stays ASCII.
"""
from __future__ import annotations

import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from app.services import category_gate as _cg

# Applied after NFKC (so a decomposed hamza composes first) and before the shared
# normaliser. A None value drops the character.
_PREFOLD: Dict[int, Optional[int]] = {
    0x0624: 0x0648,  # hamza on waw -> waw
    0x0626: 0x064A,  # hamza on ya -> ya
    0x06CC: 0x064A,  # Persian ya -> ya
    0x06A9: 0x0643,  # Persian kaf -> kaf
    0x0671: 0x0627,  # alef wasla -> alef
    0x0621: None,    # lone hamza -> dropped
}


def _cps(*code_points: int) -> str:
    return "".join(chr(cp) for cp in code_points)


# The Arabic (101) layout, unshifted keys: key -> the letters it types.
_KEYS: Dict[str, str] = {
    "q": _cps(0x0636), "w": _cps(0x0635), "e": _cps(0x062B), "r": _cps(0x0642),
    "t": _cps(0x0641), "y": _cps(0x063A), "u": _cps(0x0639), "i": _cps(0x0647),
    "o": _cps(0x062E), "p": _cps(0x062D), "[": _cps(0x062C), "]": _cps(0x062F),
    "a": _cps(0x0634), "s": _cps(0x0633), "d": _cps(0x064A), "f": _cps(0x0628),
    "g": _cps(0x0644), "h": _cps(0x0627), "j": _cps(0x062A), "k": _cps(0x0646),
    "l": _cps(0x0645), ";": _cps(0x0643), "'": _cps(0x0637),
    "z": _cps(0x0626), "x": _cps(0x0621), "c": _cps(0x0624), "v": _cps(0x0631),
    "b": _cps(0x0644, 0x0627), "n": _cps(0x0649), "m": _cps(0x0629),
    ",": _cps(0x0648), ".": _cps(0x0632), "/": _cps(0x0638),
    "`": _cps(0x0630),
}
# Each single letter back to its key (the lam-alef key types two letters, so it
# has no single-letter inverse: lam and alef map to their own keys).
_REVERSE: Dict[str, str] = {letters: key for key, letters in _KEYS.items() if len(letters) == 1}

_BY = _cps(0x0645, 0x0646)
_LATIN_VOWELS = frozenset("aeiou")
_ARABIC_LONG_VOWELS = frozenset(_cps(0x0627) + _cps(0x0648) + _cps(0x064A))


def _prefold(text: str) -> str:
    out: List[str] = []
    for ch in unicodedata.normalize("NFKC", text[: _cg.MAX_TEXT_CHARS]):
        cp = ord(ch)
        if cp in _PREFOLD:
            mapped = _PREFOLD[cp]
            if mapped is not None:
                out.append(chr(mapped))
            continue
        out.append(ch)
    return "".join(out)


def search_tokens(text: Any) -> List[str]:
    """The search form: the six folds, then category_gate.normalize; [] for non-text."""
    if not isinstance(text, str) or not text:
        return []
    return [token for token in _cg.normalize(_prefold(text)) if token]


def _swap(text: str, table: Dict[str, str]) -> Optional[str]:
    out: List[str] = []
    seen = False
    for ch in text:
        if ch in table:
            out.append(table[ch])
            seen = True
        elif ch.isspace() or "0" <= ch <= "9":
            out.append(ch)
        else:
            return None
    return "".join(out) if seen else None


def keyboard_swap(text: Any) -> Optional[str]:
    """The text as typed on the other layout, or None (non-text, mixed scripts,
    a character of neither table, or no letter at all). ASCII capitals are lowered
    first; ASCII digits and white space pass through."""
    if not isinstance(text, str):
        return None
    lowered = "".join(ch.lower() if "A" <= ch <= "Z" else ch for ch in text)
    forward = _swap(lowered, _KEYS)
    if forward is not None:
        return forward
    return _swap(text, _REVERSE)


def by_split(text: Any) -> Optional[Tuple[str, str]]:
    """(product, house) when exactly one standalone Arabic "by" stands between two
    non-empty parts; the parts come back as typed (white space collapsed)."""
    if not isinstance(text, str):
        return None
    words = text.split()
    hits = [index for index, word in enumerate(words) if word == _BY]
    if len(hits) != 1:
        return None
    index = hits[0]
    if index == 0 or index == len(words) - 1:
        return None
    return " ".join(words[:index]), " ".join(words[index + 1:])


def _is_arabic_letter(ch: str) -> bool:
    return 0x0600 <= ord(ch) <= 0x06FF and unicodedata.category(ch).startswith("L")


def skeleton(text: Any) -> str:
    """A consonant key: per search token, the first character kept, then the Latin
    vowels a e i o u (a Latin token) or the Arabic alef, waw and ya (an Arabic
    token) dropped; other tokens (digits) kept; "" when there is no token."""
    parts: List[str] = []
    for token in search_tokens(text):
        first, rest = token[0], token[1:]
        if "a" <= first <= "z":
            rest = "".join(ch for ch in rest if ch not in _LATIN_VOWELS)
        elif _is_arabic_letter(first):
            rest = "".join(ch for ch in rest if ch not in _ARABIC_LONG_VOWELS)
        parts.append(first + rest)
    return " ".join(parts)
