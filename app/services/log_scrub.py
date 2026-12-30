"""Leaf helpers that make exception text safe for a log line (session 70, OAI_OBS item 3).

Four public helpers:

- ``safe_exc(exc)`` -- the R-W18 scrubber, moved here verbatim from
  ``structured_comparison_service`` (which re-exports it as ``_safe_exc``):
  URL userinfo, query string and fragment stripped, line breaks collapsed,
  truncated to 200 characters. Its output is unchanged for every input.
- ``exc_summary(exc)`` -- ``"<TypeName>: <scrubbed text>"``, or the bare
  ``<TypeName>`` when the text is empty. An httpx transport timeout or a
  no-arg ``TimeoutError()`` has an EMPTY ``str(e)``, so an f-string log line
  carried only its prefix (the empty-message Sentry issues). The typed texts of
  the request are hidden in the text as it came (LOG-RED-5). The text is cut
  to its first 16,384 characters (U8d SR3), then scrubbed with the R-W18 URL
  scrub and the Sentry key patterns (``sentry_service._scrub_string``), before
  the 200-character cut. A word beside a typed text can be ``[redacted]``.
- ``exc_place(exc)`` -- `` at app/services/x.py:12``: where in our own code the
  error came up (LOG-RED-5), for the line of a failed model call, which prints no
  traceback.
- ``trace_text(exc, places)`` -- a whole traceback in which ``exc_summary``
  names each error (LOG-RED-5), for the log formatter.

This module is a LEAF: besides the standard library it imports only
``sentry_service._scrub_string`` and ``app.utils.typed_text``, which import no
service that logs with it, so ``serper_service`` and ``extraction_service``
import it at module top without the ``structured_comparison_service`` import
cycle.
"""
import os
import re
import traceback

from app.services.sentry_service import _scrub_string
from app.utils import typed_text

# R-W18 (W1-8d) — bound + scrub exception text before it reaches an INFO drop
# line. LOCAL on purpose: sentry_service._scrub_query_string keeps `api_key=`
# and never strips URL userinfo (measured), so it cannot be reused here.
# Every `<scheme>://<token>` (http, https, socks5, ... — a proxy URL is the
# threat; the scheme quantifier is BOUNDED so a long letter run stays linear) is
# rewritten by _safe_exc_url: userinfo = everything up to the LAST '@' in the
# token, so a '@', '/' or ':' inside an unencoded password cannot leak its
# tail; the whole query string and fragment are dropped; host + path are kept.
# When the text before that '@' holds a '?' or '#', the '@' may sit in a query
# (`?email=a@b&k=SECRET`) or in a password (`user:pa?ss@host`) — the two cannot
# be told apart, so the whole token is replaced by `[redacted]`.
_SAFE_EXC_URL_RE = re.compile(r"(?i)([a-z][a-z0-9+.\-]{0,15}://)(\S*)")
_SAFE_EXC_LINEBREAK_RE = re.compile(r"[\r\n\x0b\x0c\x1c-\x1e\x85\u2028\u2029]+")
_SAFE_EXC_MAX_CHARS = 200
# U8d SR3 (#321 PER-6): exc_summary scrubs at most this many characters of
# str(exc); the key patterns are quadratic on long text (5.25 s at 368 KB).
_EXC_SUMMARY_SCRUB_CAP = 16384
# LOG-RED-5: the folder ``app`` that this module lies in, and how many errors one traceback names.
_OWN_CODE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TRACE_ERRORS = 10
# LOG-RED-5: what stands between two words: blanks, or a typed text as ``typed_text.hide`` writes it.
_BETWEEN_WORDS_RE = re.compile(r"(\s+|typed_[a-z]+:(?:[0-9a-f]{12}|none))")
_LETTER_RE = re.compile(r"[^\W_]")


def _safe_exc_url(m: "re.Match[str]") -> str:
    scheme, rest = m.group(1), m.group(2)
    at = rest.rfind("@")
    if at != -1:
        if "?" in rest[:at] or "#" in rest[:at]:
            return scheme + "[redacted]"
        rest = rest[at + 1:]
    for sep in ("?", "#"):
        cut = rest.find(sep)
        if cut != -1:
            rest = rest[:cut]
    return scheme + rest


def _scrub_text(text: str) -> str:
    """The R-W18 text steps, in order: URL scrub, line-break collapse, then the
    200-character cut (always last, so a cut never lands inside a credential)."""
    text = _SAFE_EXC_URL_RE.sub(_safe_exc_url, text)
    text = _SAFE_EXC_LINEBREAK_RE.sub(" ", text)
    return text[:_SAFE_EXC_MAX_CHARS]


def safe_exc(exc: BaseException) -> str:
    """`str(exc)` made safe for a grep-stable INFO line: userinfo and the query
    string stripped from every http(s) URL, line breaks collapsed to one space,
    truncated to 200 chars. Scrubs the FULL text before truncating so a cut can
    never land inside a URL's credentials."""
    try:
        text = str(exc)
    except Exception:  # noqa: BLE001 — a broken __str__ must not break logging
        return f"<unprintable {type(exc).__name__}>"
    return _scrub_text(text)


def _cleaned(text: str) -> str:
    """The cleaning of ``exc_summary``, in its order: the first 16,384 characters, the addresses, the shapes of a key,
    the line breaks, the blanks in front."""
    text = _SAFE_EXC_URL_RE.sub(_safe_exc_url, text[:_EXC_SUMMARY_SCRUB_CAP])
    text = _scrub_string(text)
    return _SAFE_EXC_LINEBREAK_RE.sub(" ", text).lstrip()


def _hidden_and_cleaned(text: str) -> str:
    """LOG-RED-5: the typed texts of the request are hidden in ``text`` as it came, since the cleaning can change one
    so that ``typed_text`` does not know it any more; then the text is cleaned. But a typed text can also be a part of
    a key, or the word in front of it, and once that is hidden the cleaning does not know the key. So the text is
    cleaned as it came, too, and a word stays only when it stands in the words of that second text as often as here,
    or when it has no letter and no digit. Behind each cleaning the typed texts are hidden once more: it can bring the
    parts of one together. In such a text no more is looked at than one line can say."""
    text = text[: 2 * _EXC_SUMMARY_SCRUB_CAP]  # so that a typed text across the end of what is cleaned is known, too
    hidden, cleaned = typed_text.hide(text), typed_text.hide(_cleaned(text))
    if hidden != text:
        parts = _BETWEEN_WORDS_RE.split(typed_text.hide(_cleaned(hidden)))
        here, there = " ".join(parts[::2]), " ".join(_BETWEEN_WORDS_RE.split(cleaned)[::2])
        parts = parts[: 2 * _SAFE_EXC_MAX_CHARS]
        stays = [here.count(w) <= there.count(w) or not _LETTER_RE.search(w) for w in parts[::2]]
        parts[::2] = [w if stay else "[redacted]" for w, stay in zip(parts[::2], stays)]
        cleaned = "".join(parts)
    return cleaned


def exc_summary(exc: BaseException) -> str:
    """The exception TYPE plus its scrubbed text, for a constant %-template log
    argument: ``"ReadTimeout"`` when ``str(exc)`` is empty or whitespace,
    otherwise ``"ValueError: bad"``.

    Scrub order: the text is cut to its first 16,384 characters (U8d SR3);
    then the R-W18 URL scrub (userinfo, query, fragment) and the Sentry key
    shapes (``_scrub_string``: JWT, ``sk-`` keys, ``fc-`` keys, keys
    quoted with stars, 32+ hex tokens, ``Bearer`` tokens), both on that text;
    then the line-break collapse, leading whitespace dropped, and the 200-character
    cut LAST, so that cut never lands inside a credential. The URL scrub goes
    FIRST because a key-shape replacement can swallow the scheme of a URL
    glued to it (``Bearer https://u:p@h``, or a JWT / 32-hex run directly
    before ``https://``); the URL scrub would then no longer see
    ``scheme://`` and the userinfo would survive. Before all this the typed
    texts of the request are hidden (LOG-RED-5, ``_hidden_and_cleaned``), since
    the cleaning and the cuts can leave a rest of one that is not known any
    more; a word beside one that may be a part of a key is ``[redacted]``. Leading
    whitespace is dropped before the cut so it cannot use up the 200 characters. The type
    name is collapsed to one line as well. It only ever removes text that
    ``str(exc)`` already held, and never raises: a broken ``__str__`` yields
    ``"<unprintable TypeName>"``.
    """
    name = _SAFE_EXC_LINEBREAK_RE.sub(" ", type(exc).__name__)
    try:
        text = str(exc)
    except Exception:  # noqa: BLE001 — a broken __str__ must not break logging
        return f"<unprintable {name}>"
    try:
        typed_text.request_mark()  # raises when a text of this request could not be noted
        text = _hidden_and_cleaned(text)
    except Exception:  # noqa: BLE001 -- then nothing of the error's text is said
        return name
    text = text[:_SAFE_EXC_MAX_CHARS]
    if not text.strip():
        return name
    return f"{name}: {text}"


def exc_place(exc: BaseException) -> str:
    """LOG-RED-5: `` at app/services/x.py:12``, the last place of our own code in the error's traceback; an empty
    text when there is none. Goes behind ``exc_summary`` in the line of a failed model call, which prints no
    traceback. Never raises."""
    try:
        found, step = "", exc.__traceback__
        while step is not None:
            path = os.path.abspath(step.tb_frame.f_code.co_filename)
            if path.startswith(_OWN_CODE + os.sep):
                inside = os.path.relpath(path, os.path.dirname(_OWN_CODE)).replace(os.sep, "/")
                found = f" at {inside}:{step.tb_lineno}"
            step = step.tb_next
        return found
    except Exception:  # noqa: BLE001 -- a log line never costs the answer
        return ""


def trace_text(exc: BaseException, places=None) -> str:
    """LOG-RED-5: the traceback as Python prints it, the errors behind ``exc`` first, but each error is named by
    ``exc_summary``. ``places`` is the traceback to print for ``exc`` itself, its own when None. At most 10 errors,
    in a chain the ones nearest to ``exc``; the notes of an error are not printed. Never raises."""
    try:
        return "\n\n".join(_trace_parts(exc, places, []))
    except Exception:  # noqa: BLE001 -- as in exc_summary
        return type(exc).__name__


def _trace_parts(error, places, seen):
    if len(seen) >= _TRACE_ERRORS or any(error is known for known in seen):
        return []
    seen.append(error)
    if error.__cause__ is not None:
        behind, between = error.__cause__, "The above exception was the direct cause of the following exception:"
    else:
        behind = None if error.__suppress_context__ else error.__context__
        between = "During handling of the above exception, another exception occurred:"
    parts = _trace_parts(behind, None, seen) if behind is not None else []
    if parts:
        parts.append(between)
    module = type(error).__module__
    said = exc_summary(error) if module in ("builtins", "__main__") else f"{module}.{exc_summary(error)}"
    frames = error.__traceback__ if places is None else places
    if frames is not None:
        said = "Traceback (most recent call last):\n" + "".join(traceback.format_tb(frames)) + said
    parts.append(said)
    group = error.exceptions if isinstance(error, BaseExceptionGroup) else ()
    for number, inner in enumerate(group, 1):
        more = _trace_parts(inner, None, seen)
        if more:
            parts += [f"Error {number} of {len(group)} in this group:", *more]
    return parts
