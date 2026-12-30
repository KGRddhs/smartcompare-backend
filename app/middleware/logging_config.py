"""Structured logging configuration -- JSON format for production, readable for dev."""

import logging
import re
import sys
import json
import traceback
from datetime import datetime, timezone

from app.services.log_scrub import trace_text
from app.utils import typed_text

#: The line that names what the CATALOGUE holds for a request (product_resolver): the house and the
#: line stay readable in it, only a number or a mail address of the request does not.
_CATALOGUE_LINE = ("app.services.product_resolver", "[RESOLVE] a=")
#: asyncio's own words come first; behind the first bracket or quotation mark it prints objects.
_ASYNCIO_OBJECT = re.compile(r"[(<\[{'\"\n]")
#: what a task was doing, as asyncio writes it: the name of a function and the place in its file
_ASYNCIO_CORO = re.compile(r"coro=<([\w.<>]+)\(\) [a-z, ]+ at ([^<>'\"\n]+:\d+)>")


def _exception_text(exc_info):
    """LOG-RED-5: the traceback of a line: its places as Python prints them, each error by its type
    and its cleaned text."""
    kind, error, places = exc_info
    if error is not None:
        return trace_text(error, places)
    return kind.__name__ if kind else "NoneType: None"  # Python's own words for no error at all


class StructuredFormatter(logging.Formatter):
    """Format log records as single-line JSON for machine parsing.

    LOG-RED-2: the texts of the request that a line belongs to are printed as their tokens
    (app/utils/typed_text.py), and such a line gets the request's short id, ``rid``. A line that
    cannot be made this way says "message withheld": an error that leaves a formatter would make
    logging print the raw arguments.
    """

    def format(self, record):
        try:
            return self._line(record)
        except Exception as exc:  # noqa: BLE001 -- never the raw arguments
            fault = isinstance(exc, typed_text.BoxFault)
            return json.dumps(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "level": record.levelname,
                    "module": record.module,
                    "line": record.lineno,
                    "message": "message withheld",
                    "reason": str(exc) if fault else type(exc).__name__,
                }
            )

    def formatException(self, ei):
        return _exception_text(ei)

    def _line(self, record):
        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "module": record.module,
            "message": record.getMessage(),
        }

        # Include request_id if attached to record
        request_id = getattr(record, "request_id", None)
        if request_id:
            log_entry["request_id"] = request_id

        # Include exception traceback
        if record.exc_info and record.exc_info[0]:
            log_entry["exception"] = self.formatException(record.exc_info)

        if record.name == "asyncio":
            _without_values(log_entry, record)
        rid = typed_text.request_mark()
        if rid:
            name, start = _CATALOGUE_LINE
            catalogue = record.name == name and str(record.msg).startswith(start)
            for part in ("message", "exception"):
                if part in log_entry:
                    log_entry[part] = typed_text.hide(log_entry[part], catalogue)
            log_entry["rid"] = rid

        return json.dumps(log_entry)


def _without_values(log_entry, record):
    """asyncio writes its lines when an object is cleared away, outside every request, and prints
    the object and the words of its exception. What stays: its own words, the function that the
    task ran and its place, the type of the exception (with the system's error number) and the
    places of its traceback."""
    said = log_entry["message"]
    words = _ASYNCIO_OBJECT.split(said, maxsplit=1)[0].strip() or "asyncio message"
    coro = _ASYNCIO_CORO.search(said)
    if coro:
        words += " coro=%s at %s" % coro.groups()
    if "exception" in log_entry:
        kind, value, places = record.exc_info
        number = getattr(value, "errno", None) if isinstance(value, OSError) else None
        words += ": %s" % kind.__name__ + (
            " errno=%d" % number if isinstance(number, int) else ""
        )
        log_entry["exception"] = "".join(traceback.format_tb(places)) + kind.__name__
    log_entry["message"] = words


class QuietStreamHandler(logging.StreamHandler):
    """A line that cannot be written: Python's own handler prints its raw arguments on stderr, this
    one names the place and the type of the error."""

    def handleError(self, record):
        try:
            kind = sys.exc_info()[0]
            sys.stderr.write(
                "log line not written: module=%s line=%d reason=%s\n"
                % (record.module, record.lineno, kind.__name__ if kind else "none")
            )
        except Exception:  # noqa: BLE001 -- nothing is left to write to
            pass


def configure_logging(level: str = "INFO"):
    """Configure structured JSON logging for all loggers."""
    log_level = getattr(logging, level.upper(), logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    # Clear existing handlers to avoid duplicates
    root_logger.handlers.clear()

    # Structured JSON handler to stdout
    handler = QuietStreamHandler(sys.stdout)
    handler.setFormatter(StructuredFormatter())
    root_logger.addHandler(handler)

    # LOG-RED-5: uvicorn prints an error that went past the whole application, with a formatter
    # that it made before app.main was imported. Its lines keep their form; the traceback
    # behind one is ours.
    for theirs in logging.getLogger("uvicorn").handlers:
        if theirs.formatter is not None:
            theirs.formatter.formatException = _exception_text

    # Quiet noisy third-party loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
