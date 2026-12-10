"""SHOPS-3b: two sample addresses of the last shop batch, so that the page check can pass.

Ruling ORCH-GROW-P (10 Dec 2026): in data/bh_gcc_source_candidates_round4.json the sample address of
exactly two objects changes, and the generated data/bh_gcc_sources.json carries the same two addresses;
nothing else in either file changes. The two addresses are copied byte for byte from the relay's research
page; each is a product page that shows one current price with its currency.

  R01  the two candidate objects carry the new sample address exactly (red at base)
  R02  the two generated catalogue rows carry it exactly (red at base)
  C01  the other four objects and rows of unit SHOPS-3 are unchanged, and so is every field of the two
       changed ones but the address
  C02  nothing else in either file changes: the files with the two addresses masked equal base, so the
       row count, the order and every other field are kept
  C03  the catalogue is the generator's own dump of its rows

Hermetic: the standard library only; the files are read as JSON (a Windows checkout's CRLF does not
matter), and the byte check of C03 folds CRLF to LF only on Windows. Pure ASCII, LF.
"""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = "data/bh_gcc_source_candidates_round4.json"
CATALOGUE = "data/bh_gcc_sources.json"
NEW_SAMPLES = {
    "joud-perfume.com": "https://joud-perfume.com/product/%d9%85%d8%ac%d9%85%d9%88%d8%b9%d8%a9-%d8%b9%d8%a8%d9%82-%d8%a7%d9%84%d8%b9%d9%88%d8%af/",
    "oudarts.com": "https://oudarts.com/product/blue-oud/",
}
OTHER_SHOPS3_HOSTS = ("dkhoun.com.sa", "luluatalteib.com", "opulent-perfumes.ae", "oud.summow.om")
MASK = "<the sample address of SHOPS-3b>"
CAND_ROWS = 31
CAT_ROWS = 381
#: sha256 values recorded at base e92fa437 by the lane's build script over the canonical JSON (_canon); MASKED_CAND_SHA and MASKED_CAT_SHA re-recorded by SHOPS-4.
OTHERS_CAND_SHA = "ba03ec4894a507e2f228f486971b9aad750a1c754e85b71002abb2a4629ff99c"
OTHERS_ROW_SHA = "a5d3e7ce25c22daeb7c8358ffc3d03186c029dc495c21c7cc5883d4b53eeb45e"
CHANGED_CAND_REST_SHA = "e396354fa28f25c9d0bf5dbb29c3321781e6a57bb4b9196a25e4548cd3db5282"
CHANGED_ROW_REST_SHA = "9ec561f5532fcf8ae186e772f9f6bc51d2ccd2068ebb5234d46ec60a67c9297c"
MASKED_CAND_SHA = "dfd0d0a5fc827067816c8574c6d35278de87f3638a072a6d1bbdf70d102e8da0"
MASKED_CAT_SHA = "e190b29947c96f4d8c3b42d3bb7f3d55a0def68d39c4d878c73d7ab0d4c9b2c0"


def _rows(root, rel):
    rows = json.loads((Path(root) / rel).read_text(encoding="utf-8"))
    assert isinstance(rows, list), "%s is not a list" % rel
    return rows


def _by_domain(rows):
    out = {}
    for r in rows:
        if isinstance(r, dict) and isinstance(r.get("domain"), str):
            assert r["domain"] not in out, "two rows for %s" % r["domain"]
            out[r["domain"]] = r
    return out


def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _masked(rows, key):
    out = []
    for r in rows:
        if isinstance(r, dict) and r.get("domain") in NEW_SAMPLES:
            r = dict(r)
            r[key] = MASK
        out.append(r)
    return out


def _blob_bytes(path):
    """The file's bytes as the repository stores them: CRLF folded to LF on a Windows checkout only."""
    raw = Path(path).read_bytes()
    if os.name == "nt":
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def _check_r01(root):
    rows = _by_domain(_rows(root, CANDIDATES))
    for host, want in sorted(NEW_SAMPLES.items()):
        assert host in rows, "no candidate object for %s" % host
        assert rows[host].get("sample_pdp_url") == want, "%s: the candidate's sample address" % host


def _check_r02(root):
    rows = _by_domain(_rows(root, CATALOGUE))
    for host, want in sorted(NEW_SAMPLES.items()):
        assert host in rows, "no catalogue row for %s" % host
        assert rows[host].get("sample_url") == want, "%s: the catalogue row's sample address" % host


def _check_c01(root):
    cand = _by_domain(_rows(root, CANDIDATES))
    cat = _by_domain(_rows(root, CATALOGUE))
    for host in OTHER_SHOPS3_HOSTS + tuple(NEW_SAMPLES):
        assert host in cand and host in cat, "unit SHOPS-3 lost %s" % host
    got = _sha("\n".join(_canon(cand[h]) for h in OTHER_SHOPS3_HOSTS))
    assert got == OTHERS_CAND_SHA, "another SHOPS-3 candidate object changed"
    got = _sha("\n".join(_canon(cat[h]) for h in OTHER_SHOPS3_HOSTS))
    assert got == OTHERS_ROW_SHA, "another SHOPS-3 catalogue row changed"
    rest = [{k: v for k, v in cand[h].items() if k != "sample_pdp_url"} for h in sorted(NEW_SAMPLES)]
    assert _sha("\n".join(_canon(r) for r in rest)) == CHANGED_CAND_REST_SHA, "a changed object moved beyond its address"
    rest = [{k: v for k, v in cat[h].items() if k != "sample_url"} for h in sorted(NEW_SAMPLES)]
    assert _sha("\n".join(_canon(r) for r in rest)) == CHANGED_ROW_REST_SHA, "a changed row moved beyond its address"


def _check_c02(root):
    cand = _rows(root, CANDIDATES)
    cat = _rows(root, CATALOGUE)
    assert len(cand) == CAND_ROWS, "candidate objects: %d" % len(cand)
    assert len(cat) == CAT_ROWS, "catalogue rows: %d" % len(cat)
    assert _sha(_canon(_masked(cand, "sample_pdp_url"))) == MASKED_CAND_SHA, "the candidates file changed beyond the two addresses"
    assert _sha(_canon(_masked(cat, "sample_url"))) == MASKED_CAT_SHA, "the catalogue changed beyond the two addresses"


def _check_c03(root):
    path = Path(root) / CATALOGUE
    raw = _blob_bytes(path)
    rows = json.loads(raw.decode("utf-8"))
    dumped = json.dumps(rows, indent=1, ensure_ascii=False).encode("utf-8")
    assert raw == dumped, "the catalogue is not the generator's dump of its rows"


def test_shops_3b_r01_candidate_sample_addresses():
    _check_r01(ROOT)


def test_shops_3b_r02_catalogue_sample_addresses():
    _check_r02(ROOT)


def test_shops_3b_c01_rest_of_shops3_unchanged():
    _check_c01(ROOT)


def test_shops_3b_c02_nothing_else_changes():
    _check_c02(ROOT)


def test_shops_3b_c03_catalogue_is_the_generators_dump():
    _check_c03(ROOT)
