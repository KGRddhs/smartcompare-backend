"""A whole comparison without a request leaving: every fetcher of the service gets a canned answer.

``CannedWeb(pairs)`` answers searches, shop pages, shop lists and the model with the names of the
pair that a request asks for. All names and hosts are invented (``example.test``).
"""

import asyncio
import functools
import json
import re
import socket
import ssl
from urllib.parse import unquote_plus, urlencode, urlsplit

import httpx
import httpx2

#: the hosts of the test client itself
OURS = ("testserver", "test")
#: stands in a model request that carries a picture
PICTURE = '"type": "image_url"'
#: one JSON object that every prompt of a comparison accepts as its answer
MODEL = {
    "comparison_type": "value",
    "amount": 12.5,
    "currency": "BHD",
    "retailer": "Example Shop",
    "url": "https://shop.example.test/one",
    "average_rating": 4.2,
    "total_reviews": 40,
    "review_summary": {"pros": ["long lasting on skin"], "cons": ["small bottle"]},
    "winner_index": 0,
    "winner_reason": "Better value for daily wear.",
    "key_tradeoff": "Price against depth.",
    "recommendation": "Pick the first one for daily wear.",
    "key_differences": [],
    "concentration": "Eau de Parfum",
    "size": "100 ml",
    "longevity": "8 hours",
}


def _slug(text):
    return re.sub(r"[\W_]+", "-", text).strip("-").lower()


class CannedWeb:
    """``pairs``: {a word of the request: (first name, second name)}, the names as the model reads
    them. The pair under "photo" is read from pictures. ``no_offers``: words whose searches find
    no shop offer, so that the shops themselves are asked. ``priceless``: nothing names a price that
    counts, so that every later source is asked. ``wait``: seconds before an answer.
    """

    def __init__(self, pairs, no_offers=(), wait=0.0, priceless=False):
        self.pairs = pairs
        self.no_offers = no_offers
        self.wait = wait
        self.priceless = priceless
        self.hosts, self.searches = [], []

    def _names(self, asked):
        plain = asked.lower()
        if PICTURE in asked and "photo" in self.pairs:
            return self.pairs["photo"]
        for word, names in self.pairs.items():
            asked_for = word != "photo" and word in plain
            if asked_for or any(name.split()[0].lower() in plain for name in names):
                return names
        return ("Plain One", "Plain Two")

    def _name(self, asked):
        names = self._names(asked)
        return next(
            (n for n in names if n.split()[0].lower() in asked.lower()), names[0]
        )

    # ------------------------------------------------------------------ the answers
    def body(self, url, content):
        parts = urlsplit(url)
        host = parts.hostname or ""
        self.hosts.append(host)
        try:
            sent = json.loads(content) if content else {}
        except ValueError:
            sent = {}
        asked = json.dumps(sent, ensure_ascii=False) + " " + unquote_plus(url)
        if host == "api.openai.com":
            return self._model(parts.path, sent, asked)
        if host == "google.serper.dev":
            return self._search(str(sent.get("q", "")))
        if parts.path.endswith("/products.json"):
            names = [n for pair in self.pairs.values() for n in pair]
            return {
                "products": [] if self.priceless else [self._listed(n) for n in names]
            }
        if re.search(r"json|api|graphql", parts.path):
            return {"products": [], "items": [], "echo": unquote_plus(parts.query)}
        return self._page(url, self._name(asked))

    def _model(self, path, sent, asked):
        if path.endswith("/moderations"):
            clean = {"flagged": False, "categories": {}, "category_scores": {}}
            return {"id": "modr-1", "model": "x", "results": [clean]}
        products = [
            {
                "brand": "",
                "name": name,
                "variant": None,
                "category": "fragrances",
                "search_query": name,
                "confidence": 0.9,
            }
            for name in self._names(asked)
        ]
        prompt = json.dumps(sent.get("messages", [])[:1])
        model = dict(MODEL, amount=None) if self.priceless else MODEL
        answer = dict(model, products=products) if "search_query" in prompt else model
        if PICTURE in asked:
            answer = products
        message = {"role": "assistant", "content": json.dumps(answer)}
        return {
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "created": 1,
            "model": str(sent.get("model", "x")),
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }

    def _search(self, asked):
        self.searches.append(asked)
        link = "https://shop.example.test/" + _slug(asked)
        item = {
            "title": asked + " Eau de Parfum 100ml",
            "link": link,
            "source": "Example Shop",
            "price": "BHD 12.500",
            "rating": 4.4,
            "ratingCount": 120,
            "imageUrl": "https://img.example.test/%s.jpg" % _slug(asked),
            "snippet": asked + " costs BHD 12.500 and lasts eight hours",
        }
        offers = not any(word in asked.lower() for word in self.no_offers)
        if self.priceless:  # a copy is no offer
            item.update(title="Replica of " + item["title"], snippet=asked)
        return {
            "searchParameters": {"q": asked},
            "shopping": [item] if offers else [],
            "organic": [item, dict(item, link=link + "?ref=2")],
            "images": [item],
        }

    def _listed(self, name):
        size = {"id": 1, "title": "100ml", "price": "12.500", "available": True}
        return {
            "id": 1,
            "title": name + " EDP 100ml",
            "handle": _slug(name),
            "vendor": "House",
            "variants": [size],
            "images": [],
        }

    def _page(self, url, name):
        offer = {"@type": "Offer", "price": "12.500", "priceCurrency": "BHD"}
        product = {"@type": "Product", "name": name + " 100ml", "offers": offer}
        if self.priceless:
            del product["offers"]
        return (
            "<html><head><title>%s</title><script type='application/ld+json'>%s</script>"
            "</head><body>%s</body></html>" % (name, json.dumps(product), url)
        )

    # ------------------------------------------------------------------ the fetchers
    def install(self, monkeypatch):
        for library in (httpx, httpx2):
            self._install_client(monkeypatch, library)
        # one TLS context for all clients: making one reads the whole list of certificates
        shared = functools.lru_cache(maxsize=None)(ssl.create_default_context)
        monkeypatch.setattr(ssl, "create_default_context", shared)
        # the address check of a link asks for the host's number: a public one, never contacted
        number = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))
        monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_kw: [number])
        from curl_cffi import requests as curl

        def reply(url, params=None, data=None, json_body=None):
            if params:
                url += ("&" if "?" in url else "?") + urlencode(params)
            return _Reply(
                url, self.body(url, json.dumps(json_body) if json_body else data)
            )

        def fetch(url, *_a, params=None, data=None, json=None, **_kw):
            return reply(url, params, data, json)

        monkeypatch.setattr(curl, "get", fetch)
        monkeypatch.setattr(curl, "post", fetch)
        monkeypatch.setattr(
            curl, "request", lambda _method, url, *a, **kw: fetch(url, *a, **kw)
        )
        monkeypatch.setattr(
            curl.Session,
            "request",
            lambda _self, _method, url, *a, **kw: fetch(url, *a, **kw),
        )
        return self

    def _install_client(self, monkeypatch, library):
        async_send, send = library.AsyncClient.send, library.Client.send

        def answer(request):
            body = self.body(str(request.url), request.content)
            if isinstance(body, str):
                return library.Response(200, html=body, request=request)
            return library.Response(200, json=body, request=request)

        async def fake_async(client, request, **kw):
            if request.url.host in OURS:
                return await async_send(client, request, **kw)
            await asyncio.sleep(self.wait)
            return answer(request)

        def fake(client, request, **kw):
            return (
                send(client, request, **kw)
                if request.url.host in OURS
                else answer(request)
            )

        monkeypatch.setattr(library.AsyncClient, "send", fake_async)
        monkeypatch.setattr(library.Client, "send", fake)


class _Reply:
    """What curl_cffi gives back, as far as the service reads it."""

    status_code = 200
    ok = True
    reason = "OK"
    encoding = "utf-8"

    def __init__(self, url, body):
        self.url = url
        self.text = body if isinstance(body, str) else json.dumps(body)
        self.content = self.text.encode("utf-8")
        kind = "text/html" if isinstance(body, str) else "application/json"
        self.headers = {"content-type": kind}
        self.cookies = {}
        self.history = []

    def json(self, **_kw):
        return json.loads(self.text)

    def raise_for_status(self):
        return None

    def close(self):
        return None

    def iter_content(self, *_a, **_kw):
        yield self.content
