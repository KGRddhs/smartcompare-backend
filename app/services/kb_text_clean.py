"""CK2a: the cleaner, a pure text module for catalogue names and brands.

display_text gives the text a page may show, key_text the text a key may be built from, and changes
the kinds of change display_text applies. Each takes any value and returns a str ("" for a value that
is not a str, or for ""), or a frozenset of kinds. Standard library only: no settings read, no I/O,
no log and no clock, and no function raises. In this unit the nightly reader only counts what
display_text would change in a kept name and brand; nothing is stored or keyed with it.

display_text, in this order; rule 8 repeats rules 2 to 7 until a pass changes nothing, at most
MAX_PASSES passes, a fixed cap that does not depend on the input:
  2. the character references ENTITY_PATTERN matches, one left-to-right scan per pass: a named one is
     decoded only when its name and ";" form a key of html.entities.html5 (else it stays as written);
     a numeric one is decoded with html.unescape on the reference alone, and removed when that gives
     "" or U+FFFD;
  3. every line break becomes one space (a CR LF pair is one);
  4. every other control character is removed; TAB becomes a space;
  5. U+200B becomes a space; every other format character and every lone surrogate is removed,
     but U+200C and U+200D stay;
  6. every run of white space becomes one space, and the text is stripped;
  7. NFC, in every script.
key_text runs rounds of display_text and then: U+200C and U+200D removed; the trademark, registered
and copyright signs removed; NFKC, casefold, NFKC; a combining mark at the start or right after a
space dropped; white-space runs to one space, stripped. A round runs again on its result until it
leaves its input unchanged, within one budget of MAX_PASSES passes.
"""
from __future__ import annotations

import html
import html.entities
import re
import unicodedata
from typing import Any, FrozenSet, Set, Tuple

#: the entity pattern of the baseline checks, character for character
ENTITY_PATTERN = r"&(#[0-9]+|#x[0-9a-fA-F]+|[a-zA-Z]+);"
#: every kind of change display_text applies, in this order
CHANGE_KINDS = ("entity", "entity_unknown", "entity_invalid", "line_break", "control",
                "format", "space", "nfc")
#: rule 8's fixed cap of passes, and the one pass budget of key_text's rounds
MAX_PASSES = 260

_ENTITY_RE = re.compile(ENTITY_PATTERN)
#: rule 3: a CR LF pair first, then each single line break
_BREAK_RE = re.compile("\r\n|[\n\x0b\x0c\r\x1c-\x1f\x85\U00002028\U00002029]")
#: rule 4: every control character but TAB (the Cc characters are U+0000..U+001F and U+007F..U+009F)
_CONTROL_RE = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f]")
#: rule 6 and key_text's last step: a run of white space (the \s class is str.isspace)
_SPACE_RE = re.compile(r"\s+")


def _entities(text: str, kinds: Set[str]) -> str:
    """Rule 2: one left-to-right scan; what it produces is not scanned again."""

    def decode(match: Any) -> str:
        body = match.group(1)
        if body[0] == "#":
            # html.unescape on the reference alone; leading zeros are dropped first (the same
            # number), and more than 7 decimal or 6 hex digits is past U+10FFFF, which
            # html.unescape turns into U+FFFD: so no long digit string reaches int()
            hexa = body[1:2] == "x"
            digits = body[2 if hexa else 1:].lstrip("0")
            if len(digits) > (6 if hexa else 7):
                out = "\U0000fffd"
            else:
                out = html.unescape(("&#x" if hexa else "&#") + (digits or "0") + ";")
            if out == "" or out == "\U0000fffd":
                kinds.add("entity_invalid")
                return ""
            kinds.add("entity")
            return out
        out = html.entities.html5.get(body + ";")
        if out is None:
            kinds.add("entity_unknown")
            return match.group(0)
        kinds.add("entity")
        return out

    return _ENTITY_RE.sub(decode, text)


def _breaks(text: str) -> str:
    """Rule 3."""
    return _BREAK_RE.sub(" ", text)


def _controls(text: str) -> str:
    """Rule 4."""
    return _CONTROL_RE.sub("", text).replace("\t", " ")


def _format(text: str) -> str:
    """Rule 5 (an ASCII text holds no format character and no surrogate)."""
    if text.isascii():
        return text
    out = []
    for ch in text:
        if ch == "\U0000200b":
            out.append(" ")
        elif ch in "\U0000200c\U0000200d" or unicodedata.category(ch) not in ("Cf", "Cs"):
            out.append(ch)
    return "".join(out)


def _collapse(text: str) -> str:
    """Rule 6, and key_text's last step: every run of white space to one space, stripped."""
    return _SPACE_RE.sub(" ", text).strip(" ")


def _nfc(text: str) -> str:
    """Rule 7."""
    return unicodedata.normalize("NFC", text)


def _pass(text: str) -> Tuple[str, Set[str]]:
    """Rules 2 to 7 once: the new text and the kinds this pass applied."""
    kinds: Set[str] = set()
    t = _entities(text, kinds)
    for kind, step in (("line_break", _breaks), ("control", _controls), ("format", _format),
                       ("space", _collapse), ("nfc", _nfc)):
        new = step(t)
        if new != t:
            kinds.add(kind)
            t = new
    return t, kinds


def _settle(text: str, budget: int) -> Tuple[str, Set[str], int]:
    """Rule 8: passes until one changes nothing, at most ``budget`` passes; the text (at the cap,
    the text of the last pass), the union of the kinds and the passes spent."""
    kinds: Set[str] = set()
    passes = 0
    while passes < budget:
        new, got = _pass(text)
        passes += 1
        kinds |= got
        if new == text:
            break
        text = new
    return text, kinds, passes


def display_text(value: Any) -> str:
    """The text to show; "" for a value that is not a str, or for ""."""
    if not isinstance(value, str) or not value:
        return ""
    return _settle(value, MAX_PASSES)[0]


def changes(value: Any) -> FrozenSet[str]:
    """The kinds of change display_text applies to ``value``; frozenset() when none, or not a str."""
    if not isinstance(value, str) or not value:
        return frozenset()
    return frozenset(_settle(value, MAX_PASSES)[1])


def _key_steps(text: str) -> str:
    """key_text's steps 2 to 6, on one round's display text."""
    t = text.replace("\U0000200c", "").replace("\U0000200d", "")
    t = t.replace("\U00002122", "").replace("\U000000ae", "").replace("\U000000a9", "")
    t = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", t).casefold())
    out = []
    for ch in t:
        # step 5: a combining mark is a code point of general category Mn, Mc or Me; one at the
        # start or right after a space is dropped, and so is every mark that follows it there
        if unicodedata.category(ch)[0] == "M" and (not out or out[-1] == " "):
            continue
        out.append(ch)
    return _collapse("".join(out))


def key_text(value: Any) -> str:
    """The text to build a key from; "" for a value that is not a str, or for "". Rounds of
    display_text and steps 2 to 6 run until a round leaves its input unchanged, within one budget
    of MAX_PASSES passes; when the budget is spent the last round's text is returned."""
    if not isinstance(value, str) or not value:
        return ""
    budget = MAX_PASSES
    current = value
    while True:
        shown, _, spent = _settle(current, budget)
        budget -= spent
        keyed = _key_steps(shown)
        if keyed == current or budget <= 0:
            return keyed
        current = keyed
