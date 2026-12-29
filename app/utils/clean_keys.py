"""The keys that the app sends to its services, without what came along when they were pasted.

A key that was pasted with a blank, a line end or an invisible sign is refused by the http
library, and the service it belongs to does not answer.
``app/__init__.py`` calls ``clean_keys`` before any module of the app reads its settings, so
every reader finds the clean value, in web and in the jobs. A clean value is left as it is.
"""

import os
import re

#: Keys that the app sends in a request of its own. Not here: keys that it compares a caller's
#: own with (ADMIN_API_KEY, SEARCH_LOG_SYNTHETIC_TOKEN; only checks run by hand send them), and
#: a private key, whose line ends belong to it.
SENT_KEYS = (
    "ANTHROPIC_API_KEY",
    "BRIGHTDATA_API_KEY",
    "FIRECRAWL_API_KEY",
    "NASSER_GUEST_TOKEN",
    "OPENAI_API_KEY",
    "SCRAPEDO_API_TOKEN",
    "SERPER_API_KEY",
    "SERPER_API_KEYS",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_KEY",
    "UPSTASH_REDIS_TOKEN",
    "YOUTUBE_API_KEY",
    "ZYTE_API_KEY",
)
#: signs that do not belong in a key
_STRAY = re.compile(r"[^ -~]+")


def clean_keys(env=os.environ) -> None:
    """Takes those signs, and the blanks around it, off each key of ``SENT_KEYS``. A blank
    inside a key stays: it can be sent. In the one list, a line end parts two keys."""
    for name in SENT_KEYS:
        value = env.get(name) or ""
        parted = value
        if name == "SERPER_API_KEYS":
            parted = value.strip().replace("\n", ",")
        clean = _STRAY.sub("", parted).strip()
        if clean != value:
            env[name] = clean
