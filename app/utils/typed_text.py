"""LOG-RED: the tag that stands for a typed text in a log line.

typed_text_tag(text) gives "query_hash=<12 hex digits, or none> length=<n>": a keyed code and the
length, never the text itself. One text has one code, so the tagged lines of one request can be
found together. The key is the pepper that the device keys use; it is read per call, never logged.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from typing import Any, Optional

from app.utils import request_context as _request_context

#: stands in front of the text, so that no other code made with the same key can be equal
_LABEL = "typed-text:v1:"


def _key() -> Optional[bytes]:
    """The key, or None when it is not set, blank, or no text that UTF-8 can encode."""
    pepper = (os.getenv(_request_context.PEPPER_ENV) or "").strip()
    try:
        return pepper.encode("utf-8") or None
    except UnicodeError:
        return None


def typed_text_keyed() -> bool:
    """True when the tags carry a code. app.main logs it once at startup."""
    return _key() is not None


def typed_text_tag(text: Any) -> str:
    """The tag of ``text``. The code is none without a key, and for a text that is empty or that
    UTF-8 cannot encode. Never raises."""
    typed = text if isinstance(text, str) else ""
    key, code = _key(), "none"
    if key and typed:
        try:
            message = (_LABEL + typed).encode("utf-8")
            code = hmac.new(key, message, hashlib.sha256).hexdigest()[:12]
        except UnicodeError:
            pass
    return "query_hash=%s length=%d" % (code, len(typed))
