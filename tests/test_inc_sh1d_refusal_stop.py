"""INC-SH1d: a shop whose record was made for its ``www.`` address, and the kept refusal.

With ``ENABLE_SHOPIFY_NAMED_LIVE_READ`` and ``ENABLE_HOST_STOP_AFTER_REFUSAL`` ON a
refusal at that address is kept under the shop's name without ``www.``, as before, so
the next comparison asks nothing at either address.

RED rows fail at base on an AssertionError only; the PIN row passes at base and after.
The harness (a recorder in place of ``curl_cffi.requests.get``, a fake store and clock)
is the one of tests/test_inc_sh403_host_stop.py. Synthetic hosts only; no network;
pure ASCII.
"""

from __future__ import annotations

import pytest

from tests import test_inc_sh403_host_stop as hs

_env, _hs_final, h = hs._env, hs._hs_final, hs.h

WWW = "https://www." + hs.HOST
CAT_WWW = WWW + "/products.json?limit=250"
META_WWW = WWW + "/meta.json"
LIST = hs._Resp(200, hs.CAT_TEXT, hs.JSON_TYPE)
CURRENCY = hs._Resp(200, hs.META_BHD)
both_gates = pytest.mark.parametrize("d14", [None, "true"], ids=["d14_off", "d14_on"])


def _shop(h, d14, catalog=LIST, meta=CURRENCY):
    """Both switches ON, one record made for the ``www.`` address, and these answers."""
    row = hs._row(hs.HOST)
    row["robots"]["origin"] = WWW
    hs._on(h, named=True, rows=[row])
    if d14:
        h.mp.setenv(hs.D14, d14)
    h.transport.script = {CAT_WWW: catalog, META_WWW: meta}


def _urls(h):
    return [call[1] for call in h.transport.calls]


@both_gates
def test_red_without_a_refusal_both_are_asked(h, d14):
    _shop(h, d14)
    (got,) = hs._seq([hs._cat(h)])
    assert _urls(h) == [CAT_WWW, META_WWW] and got["_store_currency"] == "BHD"
    assert h.redis.host_keys() == []


@both_gates
def test_red_a_refused_list_is_kept_for_the_shop(h, d14):
    _shop(h, d14, catalog=hs._Resp(403, "no"))
    assert hs._seq([hs._cat(h)]) == [None]
    assert _urls(h) == [CAT_WWW] and h.redis.host_keys() == [hs.KEY]
    later = [hs._cat(h), hs._meta(h), hs._feed(h, hs.FEED_WWW)]
    assert hs._seq(later) == [None, None, None]
    assert _urls(h) == [CAT_WWW]


@both_gates
def test_red_a_refused_currency_is_kept_for_the_shop(h, d14):
    _shop(h, d14, meta=hs._Resp(429, "slow"))
    hs._seq([hs._cat(h)])
    assert _urls(h) == [CAT_WWW, META_WWW] and h.redis.host_keys() == [hs.KEY]
    assert hs._seq([hs._cat(h), hs._meta(h)]) == [None, None]
    assert _urls(h) == [CAT_WWW, META_WWW]


@both_gates
@pytest.mark.parametrize("refused", [hs.PAGE, hs.PAGE_WWW], ids=["bare", "www"])
def test_pin_a_refusal_at_either_address_covers_both(h, d14, refused):
    _shop(h, d14)
    hs._seq([hs._obs(h, refused, 403, {}, "no")])
    assert hs._seq([hs._cat(h), hs._meta(h)]) == [None, None]
    assert _urls(h) == [] and h.redis.host_keys() == [hs.KEY]
