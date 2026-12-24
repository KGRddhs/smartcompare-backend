"""One short form of a web address: the scheme, the host, an explicit port and the path.

A link comparison works with the two addresses as they were given, and its answer holds them.
What is kept of that answer, and what a view of a saved one and a prompt show of it, holds
each address in the short form. No switch, no store and no network here.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

_BETWEEN = " vs "
# Behind an address in a text: one that goes on is another, longer address and stays.
_NO_MORE = r"(?![.,;:!?]*[\w%&=+/~#@$*-])"
# Behind a query string: more of it or a place on the page, without the end of a sentence.
_REST = r"(?:[&#](?:[^\s\"'<>]*[\w%&=+/~#@$*-])?)?"
# The user part of an address, in any writing; and what stands before a host with one.
_USER_PART = r"(?<=//)[^\s\"'<>/?#]*@"
_NO_LESS = r"(?<![\w.%+-])"


def short_address(address: Any) -> str:
    """The short form of an address; '' for one that cannot be read and for any other value."""
    try:
        parts = urlsplit(address if isinstance(address, str) else "")
        _ = parts.port  # ValueError on a malformed port
    except ValueError:
        return ""
    if not parts.scheme or not parts.hostname:
        return ""
    return f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}{parts.path}"


def short_pair(query: Any) -> Any:
    """The query text of a saved link comparison, "<address> vs <address>", with each address
    in the short form; what is no address stays as it came."""
    if not isinstance(query, str):
        return query
    return _BETWEEN.join(short_address(part) or part for part in query.split(_BETWEEN))


def _shortener(addresses: Iterable[Any]) -> Optional[Callable[[str], str]]:
    """What puts the short form of each of these addresses into a text; None when each one is
    short already.

    A shop may write the same page another way (its scheme, its host, a language before the
    path, a place on the page): there a given query string goes too, behind its path. With a
    user part given, no address keeps one.
    """
    # Each rule: a text, its pattern and what stands there instead.
    rules: List[Tuple[str, str, str]] = []
    for address in addresses:
        short = short_address(address)
        if not short or short == address:
            continue
        parts = urlsplit(address)
        rules.append((address, re.escape(address) + _NO_MORE, short))
        if parts.query:
            path = parts.path or "/"
            page = f"{path}?{parts.query}"
            rules.append((page, re.escape(page) + _REST + _NO_MORE, path))
        if "@" in parts.netloc:
            rules.append(("", _USER_PART, ""))
            for host in (parts.netloc, parts.netloc.lower().replace("www.", "")):
                short_host = host.rpartition("@")[2]
                rules.append((host, _NO_LESS + re.escape(host), short_host))
    if not rules:
        return None
    # The longest text first: one address may begin with, or hold, another.
    rules.sort(key=lambda rule: -len(rule[0]))
    pattern = re.compile("|".join(f"({rule[1]})" for rule in rules))
    return lambda value: pattern.sub(lambda hit: rules[hit.lastindex - 1][2], value)


def _changed(value: Any, shorten: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return shorten(value)
    if isinstance(value, dict):
        copy = {key: _changed(item, shorten) for key, item in value.items()}
        same = all(copy[key] is item for key, item in value.items())
        return value if same else copy
    if isinstance(value, (list, tuple)):
        items = [_changed(item, shorten) for item in value]
        same = all(new is old for new, old in zip(items, value, strict=True))
        return value if same else (items if isinstance(value, list) else tuple(items))
    return value


def with_short_addresses(value: Any, addresses: Iterable[Any]) -> Any:
    """The value (texts, lists and dicts) with each of these addresses in the short form
    wherever it stands. A copy: the given value is not changed, and one that holds nothing to
    shorten is handed back itself."""
    shorten = _shortener(addresses)
    return _changed(value, shorten) if shorten else value


def short_link_answer(answer: Any) -> Any:
    """The answer of a link comparison with its two addresses in the short form. The answer of
    any other comparison names no such address and is handed back itself."""
    if not isinstance(answer, dict):
        return answer
    addresses = answer.get("source_urls")
    products = answer.get("products")
    found = list(addresses) if isinstance(addresses, list) else []
    for product in products if isinstance(products, list) else []:
        if isinstance(product, dict):
            found.append(product.get("source_url"))
    return with_short_addresses(answer, found)


def short_link_product(product: Any) -> Any:
    """One product of a link comparison, the same way; any other product as it came."""
    if not isinstance(product, dict):
        return product
    return with_short_addresses(product, (product.get("source_url"),))
