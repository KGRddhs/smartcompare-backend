"""One form for the lines that a service writes about its outgoing calls.

httpx writes a line for every answered call. A service that calls ``keep_out()`` when it is
loaded sets one small filter on that line, in every process that loads the service. Its error
lines go through ``no_query``. Every other line stays as the library wrote it.
"""

from __future__ import annotations

import logging
import re

#: a parameter of the list, with its value
_VALUE_RE = re.compile(r"(?i)([?&](?:key|token|api_?key|access_token)=)[^&#\s]+")
#: the query or the part of an address, whole or relative, written plainly or encoded
_QUERY_RE = re.compile(r"(?i)(?:[?#]|%3f|%23)\S*")
#: the library's own logger, and the one of its successor, which comes with other libraries
_LOGGERS = ("httpx", "httpx2")


class _RequestLine(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            said = record.getMessage()
        except Exception:  # noqa: BLE001 -- a line that cannot be read is not written
            return False
        shown = _VALUE_RE.sub(r"\1[value]", said)
        if shown != said:
            record.msg, record.args = shown, ()
        return True


_FILTER = _RequestLine()


def keep_out() -> None:
    """Set the filter. Calling it again changes nothing."""
    for name in _LOGGERS:
        logging.getLogger(name).addFilter(_FILTER)


def no_query(text: str) -> str:
    """``text`` with every address in it cut at its question mark, a relative one and one inside
    another too."""
    return _QUERY_RE.sub("", text)
