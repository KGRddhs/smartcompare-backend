# -*- coding: utf-8 -*-
"""R1a GOLDEN IDENTITY FILE, PART ONE: the validator (test data only).

Spec: R1A_UNIT_SPEC of the S103 link lane (the research plan of 2026-11-21, section 3.3,
R1a), relay ruling ORCH-R1A-A. The file under test, tests/data/golden_identity_r1a.json,
holds 22 entries: the 8 sides of the owner's own comparisons of 2026-11-18 and the 14
probes of 2026-11-21. Each entry is a typed name with its expected identity (house, line,
concentration, size, gender) and the shop titles that must match, must be refused or are
still open, every text with its source record.

Rows V01 to V12 below. RED while the file is absent: each row fails on an AssertionError
that names the missing file. GREEN once the file exists and keeps these rules:
- every text comes from the house's own page, our own stored shop rows, our own server
  log, a live-captured repo fixture or the owner's own words; never a reference site;
- an address is a host and a path only, the host from a fixed list;
- no price, no row id, no time of a request, no personal value, and no typed text of a
  user beyond the owner's own test rows;
- an open row is never truth: a later unit reads only the match and refuse rows.

Pure: json, re, unicodedata, pathlib. No app import, no network, no marker. It reads only
the golden file and the repo fixtures that file cites. It never hashes the raw bytes (a
CRLF checkout changes them); the text is read with its line ends normalised.
"""

import codecs
import datetime
import json
import re
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GOLDEN_REL = "tests/data/golden_identity_r1a.json"
GOLDEN = REPO / "tests" / "data" / "golden_identity_r1a.json"

# --------------------------------------------------------------------- the R1a contract
# The owner's own test rows (the four comparisons of 2026-11-18): the only typed text of a
# user that the public file may hold.
SIDE_TYPED = {
    "side-01": "Maheeb Edp 200ML",
    "side-02": "Mubeen Edp 100ml",
    "side-03": "Yves Saint Laurent Y Eau de Parfum",
    "side-04": "Jean Paul Gaultier Le Male Elixir",
    "side-05": "Armani Stronger With You Intensely",
    "side-06": "Azzaro The Most Wanted Parfum",
    "side-07": "iPhone 15",
    "side-08": "Samsung Galaxy S24",
}
# Our own probe list of 2026-11-21 (not a user's text). probe-09 names no perfume yet.
PROBE_TYPED = {
    "probe-01": "Lattafa Khamrah",
    "probe-02": "Asgharali Maheeb",
    "probe-03": "Asgharali Mubeen",
    "probe-04": "Rasasi Hawas",
    "probe-05": "Al Haramain Amber Oud Gold Edition",
    "probe-06": "Ajmal Evoke",
    "probe-07": "Swiss Arabian Shaghaf Oud",
    "probe-08": "Arabian Oud Kalemat",
    "probe-09": None,
    "probe-10": "Ahmed Al Maghribi Muzn",
    "probe-11": "Afnan 9PM",
    "probe-12": "Armaf Club de Nuit Intense Man",
    "probe-13": "Dior Sauvage Eau de Parfum",
    "probe-14": "Maison Francis Kurkdjian Baccarat Rouge 540",
}
TYPED = dict(SIDE_TYPED)
TYPED.update(PROBE_TYPED)
EXPECTED_IDS = sorted(SIDE_TYPED) + sorted(PROBE_TYPED)
ORIGINS = {"side": "owner_test_2026_11_18", "probe": "probe_list_2026_11_21"}
ELECTRONICS = ("side-07", "side-08")

# Every host already appears in the public repository (source lists, fixtures, tests).
HOSTS = (
    "bh.asgharali.com",
    "bh.afnan.com",
    "perfumeqatar.com",
    "perfumeskuwait.com",
    "bh.jashanmal.com",
    "goldencollections.net",
    "oudworlds.com",
    "store.rasasi.com.sa",
    "bh.arabianoud.com",
    "fragrancebh.com",
)

META_KEYS = sorted(
    ["schema", "part", "written_on", "n_entries", "n_titles", "rule", "verdicts", "reasons"]
)
SOURCE_KEYS = sorted(["kind", "host", "path", "fixture", "seen_on", "seen_by", "via"])
ENTRY_KEYS = sorted(
    [
        "id",
        "kind",
        "origin",
        "category",
        "typed",
        "identity",
        "identity_sources",
        "house_page",
        "same_identity_as",
        "titles",
        "open",
        "status",
    ]
)
IDENTITY_KEYS = sorted(["house", "line", "concentration", "size_ml", "gender"])
TITLE_KEYS = sorted(["text", "vendor", "verdict", "reasons", "basis", "needs", "sources"])

VERDICTS = ("match", "refuse", "open")
MATCH_REASONS = ("same_product", "adds_own_house")
REFUSE_REASONS = (
    "other_house",
    "other_line",
    "other_concentration",
    "other_size",
    "other_gender",
    "set_or_kit",
    "oil_or_clone",
    "tester",
    "other_model",
)
STATUSES = ("ready", "partial", "open")
CONCENTRATIONS = ("Extrait", "Parfum Intense", "EDP", "EDT", "EDC", "Eau Fraiche", "Parfum")
GENDERS = ("men", "women", "unisex")
CATEGORIES = ("fragrances", "electronics")

KINDS = ("house_page", "own_shop_row", "server_log", "owner_statement", "shop_fixture", "shop_page")
SEEN_BY = ("owner", "agent", "our_reader", "our_server", "our_capture")
VIA = (
    "search_listing",
    "shop_feed",
    "product_page",
    "store_export",
    "store_select",
    "price_outcome",
    "owner_message",
    "repo_fixture",
    "shop_api",
)
# Which reader may stand behind which kind of source, and how it was read.
KIND_RULES = {
    "house_page": (("owner", "agent"), ("search_listing", "shop_feed", "product_page")),
    "own_shop_row": (("our_reader",), ("store_export", "store_select")),
    "server_log": (("our_server",), ("price_outcome",)),
    "owner_statement": (("owner",), ("owner_message",)),
    "shop_fixture": (("our_capture",), ("repo_fixture",)),
    "shop_page": (("agent",), ("shop_api", "product_page")),
}
STRONG_KINDS = ("house_page", "owner_statement")

KIND_WORDS = (
    "gift",
    "set",
    "box",
    "kit",
    "tester",
    "oil",
    "refill",
    "roll-on",
    "sample",
    "mini",
    "travel",
    "cufflinks",
    "deodorant",
    "hair",
    "body",
    "lotion",
    "mist",
)
SET_WORDS = ("set", "gift", "box", "kit", "cufflinks")

CONCENTRATION_FORMS = {
    "EDP": (r"\bedp\b", r"\beau de parfum\b"),
    "EDT": (r"\bedt\b", r"\beau de toilette\b"),
    "EDC": (r"\bedc\b", r"\beau de cologne\b"),
    "Parfum": (r"(?<!de )\bparfum\b",),
    "Parfum Intense": (r"\bparfum intense\b",),
    "Extrait": (r"\bextrait\b",),
    "Eau Fraiche": (r"\beau fraiche\b",),
}
GENDER_FORMS = {
    "men": ("men", "man", "homme", "him"),
    "women": ("women", "woman", "femme", "her"),
    "unisex": ("unisex",),
}

ENTRY_ID_RE = re.compile(r"^(side|probe)-[0-9]{2}$")
SOURCE_ID_RE = re.compile(r"^src-[0-9]{2}$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._~/-]*$")
FIXTURE_RE = re.compile(r"^tests/fixtures/[A-Za-z0-9_./-]+\.json$")
WORD_RE = re.compile(r"[^\W_]+(?:-[^\W_]+)*")

ADDRESS_FIELDS = ("host", "path", "fixture")
DATE_FIELDS = ("seen_on", "written_on")
URL_HINT_RE = re.compile(r"(?i)(https?:|ftp:|//|www\.)")
HOSTLIKE_RE = re.compile(
    r"(?i)\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\."
    r"(?:com|net|org|info|io|app|co|me|shop|store|online|eu|uk|sa|bh|ae|qa|kw|om|in|pk|tr)\b"
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ISO_DATE_RE = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
TIME_RE = re.compile(r"\b[0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?\b|[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:")
DIGIT_RUN_RE = re.compile(r"[0-9](?:[ -]?[0-9]){7,}")
UUID_RE = re.compile(r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
SESSION_RE = re.compile(r"(?i)\blocal_[0-9a-f]{6,}")
DRIVE_RE = re.compile(r"[A-Za-z]:[\\/]")
PRIVATE_PATH_RE = re.compile(r"(?i)(/users/|/home/|appdata|side-session|\.md\b)")
NOTE_REF_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]*:[0-9]")
IPV4_RE = re.compile(r"\b[0-9]{1,3}(?:\.[0-9]{1,3}){3}\b")
HEX_RUN_RE = re.compile(r"(?i)[0-9a-f]{32,}")
STORE_ID_RE = re.compile(r"(?i)\b[a-z]+\|[^|\s]*\|")
RULE_P_RE = re.compile(r"(?i)(approv|permission|friend)")
ID_KEY_RE = re.compile(
    r"(?i)^(row_?id|product_?id|variant_?id|offer_?id|merchant_?id|kb_?id|uuid"
    r"|request_?id|user_?id|session_?id|comparison_?id)$"
)
TIME_KEY_RE = re.compile(r"(?i)(time|timestamp|_at$|requested|created|hour)")

PRICE_KEY_RE = re.compile(r"(?i)(price|amount|currency|cost|stock)")
CURRENCY_CODES = "BHD|QAR|KWD|OMR|AED|SAR|USD|EUR|GBP"
CURRENCY_NUMBER_RE = re.compile(
    r"(?i)\b(?:" + CURRENCY_CODES + r")\s?[0-9]|[0-9]\s?(?:" + CURRENCY_CODES + r")\b"
)
MONEY_SIGN_RE = re.compile("[" + re.escape("$" + chr(0x20AC) + chr(0xA3)) + r"]\s?[0-9]")
DECIMAL_PRICE_RE = re.compile(r"\b[0-9]+\.[0-9]{2,3}\b")


# --------------------------------------------------------------------------- helpers
def _load():
    """(text, data) of the golden file. Every problem is reported by an assert."""
    assert GOLDEN.is_file(), GOLDEN_REL + " is missing"
    raw = GOLDEN.read_bytes()
    assert not raw.startswith(codecs.BOM_UTF8), GOLDEN_REL + " starts with a byte order mark"
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise AssertionError("%s is not pure ASCII (%s)" % (GOLDEN_REL, exc)) from None
    text = text.replace("\r\n", "\n")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise AssertionError("%s is not valid JSON (%s)" % (GOLDEN_REL, exc)) from None
    assert isinstance(data, dict), GOLDEN_REL + ": the top level is not an object"
    return text, data


def _entries(data):
    entries = data.get("entries")
    assert isinstance(entries, list), "entries is not a list"
    for entry in entries:
        assert isinstance(entry, dict), "an entry is not an object: %r" % (entry,)
    return entries


def _sources(data):
    sources = data.get("sources")
    assert isinstance(sources, dict), "sources is not an object"
    for sid, record in sources.items():
        assert isinstance(record, dict), "source %s is not an object" % sid
    return sources


def _titles(entry):
    titles = entry.get("titles")
    assert isinstance(titles, list), "%s: titles is not a list" % entry.get("id")
    for row in titles:
        assert isinstance(row, dict), "%s: a title row is not an object" % entry.get("id")
    return titles


def _strings(obj, where="$", key=""):
    """Yield (where, key, value) for every string value; a list item keeps its list's key."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, "%s.%s" % (where, k), str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, "%s[%d]" % (where, i), key)
    elif isinstance(obj, str):
        yield where, key, obj


def _keys(obj, where="$"):
    """Yield (where, key) for every object key."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield where, str(k)
            yield from _keys(v, "%s.%s" % (where, k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _keys(v, "%s[%d]" % (where, i))


def _is_date(value):
    if not isinstance(value, str) or not DATE_RE.match(value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _fold(value):
    return unicodedata.normalize("NFKC", value if isinstance(value, str) else "").casefold()


def _words(value):
    return WORD_RE.findall(_fold(value))


def _typed_states(field, value, typed):
    """True when the typed text itself states this identity value."""
    words = _words(typed)
    joined = " ".join(words)
    if field in ("house", "line"):
        wanted = _words(value)
        return bool(wanted) and all(w in words for w in wanted)
    if field == "concentration":
        if not isinstance(value, str):
            return False
        return any(re.search(form, joined) for form in CONCENTRATION_FORMS.get(value, ()))
    if field == "size_ml":
        if type(value) is not int:
            return False
        return re.search(r"\b%d ?ml\b" % value, joined) is not None
    if field == "gender":
        if not isinstance(value, str):
            return False
        return any(w in words for w in GENDER_FORMS.get(value, ()))
    return False


def _fixture_strings(rel):
    path = REPO / rel
    assert path.is_file(), "fixture %s is missing" % rel
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise AssertionError("fixture %s is not valid JSON (%s)" % (rel, exc)) from None
    return {value for _, _, value in _strings(obj)}


def _computed_status(titles):
    verdicts = [row.get("verdict") for row in titles]
    n_match = verdicts.count("match")
    n_refuse = verdicts.count("refuse")
    n_open = verdicts.count("open")
    if n_match + n_refuse == 0:
        return "open"
    if n_match >= 1 and n_open == 0:
        return "ready"
    return "partial"


# ------------------------------------------------------------------------------ rows
def test_v01_present_ascii_json():
    """V01: present; no byte order mark; pure ASCII; valid JSON; exactly the three top
    keys; one final newline."""
    text, data = _load()
    assert sorted(data) == ["_meta", "entries", "sources"], sorted(data)
    assert text.endswith("\n") and not text.endswith("\n\n"), (
        GOLDEN_REL + " must end with exactly one newline"
    )


def test_v02_meta():
    """V02: the _meta block: schema, part, date, counts and the code lists."""
    _, data = _load()
    meta = data.get("_meta")
    assert isinstance(meta, dict), "_meta is not an object"
    assert sorted(meta) == META_KEYS, sorted(meta)
    assert meta["schema"] == "golden_identity/1", meta["schema"]
    assert meta["part"] == "R1a", meta["part"]
    assert _is_date(meta["written_on"]), meta["written_on"]
    entries = _entries(data)
    assert meta["n_entries"] == len(EXPECTED_IDS) == len(entries), (
        meta["n_entries"],
        len(entries),
    )
    n_titles = sum(len(_titles(entry)) for entry in entries)
    assert meta["n_titles"] == n_titles, (meta["n_titles"], n_titles)
    assert meta["verdicts"] == list(VERDICTS), meta["verdicts"]
    assert meta["reasons"] == list(MATCH_REASONS + REFUSE_REASONS), meta["reasons"]
    rule = meta["rule"]
    assert isinstance(rule, str) and 40 <= len(rule) <= 400, rule


def test_v03_ids_and_coverage():
    """V03: the 22 ids in order (sides, then probes); kind, origin and category per id;
    the typed text is the R1a list exactly (no typed text of a user beyond the owner's
    own test rows); same_identity_as points both ways at the same house and line."""
    _, data = _load()
    entries = _entries(data)
    ids = [entry.get("id") for entry in entries]
    assert len(ids) == len(set(ids)), "duplicate entry ids: %r" % ids
    assert ids == EXPECTED_IDS, ids
    by_id = {entry["id"]: entry for entry in entries}
    for eid in EXPECTED_IDS:
        entry = by_id[eid]
        kind = "side" if eid.startswith("side-") else "probe"
        assert ENTRY_ID_RE.match(eid), eid
        assert entry.get("kind") == kind, (eid, entry.get("kind"))
        assert entry.get("origin") == ORIGINS[kind], (eid, entry.get("origin"))
        category = "electronics" if eid in ELECTRONICS else "fragrances"
        assert entry.get("category") == category, (eid, entry.get("category"))
        assert entry.get("typed") == TYPED[eid], (
            "%s: the typed text is not the R1a typed text; the public file holds no typed"
            " text of a user beyond the owner's own test rows" % eid
        )
        same = entry.get("same_identity_as")
        assert isinstance(same, list), (eid, same)
        assert len(same) == len(set(same)), (eid, same)
        for other in same:
            assert other in by_id and other != eid, (eid, other)
            back = by_id[other].get("same_identity_as")
            assert isinstance(back, list) and eid in back, (eid, other, back)
            mine = entry.get("identity")
            theirs = by_id[other].get("identity")
            assert isinstance(mine, dict) and isinstance(theirs, dict), (eid, other)
            for field in ("house", "line"):
                assert _fold(mine.get(field)) == _fold(theirs.get(field)), (eid, other, field)


def test_v04_entry_schema():
    """V04: exact keys, types and vocabularies of every entry and title row."""
    _, data = _load()
    for entry in _entries(data):
        eid = entry.get("id")
        assert sorted(entry) == ENTRY_KEYS, (eid, sorted(entry))
        typed = entry["typed"]
        assert typed is None or (isinstance(typed, str) and typed and typed == typed.strip()), (
            eid,
            typed,
        )
        assert entry["category"] in CATEGORIES, (eid, entry["category"])
        identity = entry["identity"]
        assert isinstance(identity, dict) and sorted(identity) == IDENTITY_KEYS, (eid, identity)
        for field in ("house", "line"):
            value = identity[field]
            assert value is None or (isinstance(value, str) and value and value == value.strip()), (
                eid,
                field,
                value,
            )
        assert identity["concentration"] is None or identity["concentration"] in CONCENTRATIONS, (
            eid,
            identity["concentration"],
        )
        size = identity["size_ml"]
        assert size is None or (type(size) is int and 1 <= size <= 9999), (eid, size)
        assert identity["gender"] is None or identity["gender"] in GENDERS, (eid, identity["gender"])
        if entry["category"] == "electronics":
            for field in ("concentration", "size_ml", "gender"):
                assert identity[field] is None, (eid, field)
        isrc = entry["identity_sources"]
        assert isinstance(isrc, dict) and sorted(isrc) == IDENTITY_KEYS, (eid, isrc)
        assert entry["house_page"] is None or isinstance(entry["house_page"], str), eid
        assert isinstance(entry["same_identity_as"], list), eid
        notes = entry["open"]
        assert isinstance(notes, list), eid
        for note in notes:
            assert isinstance(note, str) and note.strip(), (eid, note)
        assert entry["status"] in STATUSES, (eid, entry["status"])
        for row in _titles(entry):
            assert sorted(row) == TITLE_KEYS, (eid, sorted(row))
            assert isinstance(row["text"], str) and row["text"].strip(), (eid, row["text"])
            vendor = row["vendor"]
            assert vendor is None or (isinstance(vendor, str) and vendor.strip()), (eid, vendor)
            assert row["verdict"] in VERDICTS, (eid, row["verdict"])
            assert isinstance(row["reasons"], list), (eid, row["text"])
            for reason in row["reasons"]:
                assert reason in MATCH_REASONS + REFUSE_REASONS, (eid, reason)
            assert isinstance(row["basis"], list), (eid, row["text"])
            for field in row["basis"]:
                assert field in IDENTITY_KEYS, (eid, field)
            assert isinstance(row["needs"], str), (eid, row["text"])
            assert isinstance(row["sources"], list), (eid, row["text"])
            for ref in row["sources"]:
                assert isinstance(ref, str), (eid, ref)


def test_v05_identity_sources():
    """V05: a stated identity value has its sources ("typed" only where the typed text
    states it); an unknown value is null with "open", or "unstated" for a size the typed
    name lacks and for the three fields of an electronics entry."""
    _, data = _load()
    sources = _sources(data)
    for entry in _entries(data):
        eid = entry.get("id")
        identity = entry.get("identity")
        isrc = entry.get("identity_sources")
        assert isinstance(identity, dict) and isinstance(isrc, dict), eid
        typed = entry.get("typed")
        for field in IDENTITY_KEYS:
            value = identity.get(field)
            refs = isrc.get(field)
            if value is None:
                assert refs in ("open", "unstated"), (eid, field, refs)
                if refs == "unstated":
                    allowed = field == "size_ml" or (
                        entry.get("category") == "electronics"
                        and field in ("concentration", "size_ml", "gender")
                    )
                    assert allowed, (eid, field, "only a size, or an electronics field, is unstated")
                continue
            assert isinstance(refs, list) and refs, (eid, field, refs)
            assert len(refs) == len(set(refs)), (eid, field, refs)
            for ref in refs:
                if ref == "typed":
                    assert isinstance(typed, str) and _typed_states(field, value, typed), (
                        eid,
                        field,
                        value,
                        "the typed text does not state it",
                    )
                else:
                    assert ref in sources, (eid, field, ref)


def test_v06_sources():
    """V06: every source record: kind, reader and route, an ISO date not after
    written_on, host from the fixed list, path only (no scheme, query or fragment), a
    fixture path that exists in the repo."""
    _, data = _load()
    meta = data.get("_meta")
    assert isinstance(meta, dict), "_meta is not an object"
    written = meta.get("written_on")
    assert _is_date(written), written
    sources = _sources(data)
    assert sources, "no source record"
    for sid, record in sorted(sources.items()):
        assert SOURCE_ID_RE.match(sid), sid
        assert sorted(record) == SOURCE_KEYS, (sid, sorted(record))
        kind = record["kind"]
        assert kind in KINDS, (sid, kind)
        seen_by, via = KIND_RULES[kind]
        assert record["seen_by"] in SEEN_BY and record["seen_by"] in seen_by, (sid, record["seen_by"])
        assert record["via"] in VIA and record["via"] in via, (sid, record["via"])
        assert _is_date(record["seen_on"]) and record["seen_on"] <= written, (sid, record["seen_on"])
        host = record["host"]
        path = record["path"]
        fixture = record["fixture"]
        if host is not None:
            assert isinstance(host, str) and HOST_RE.match(host), (sid, host)
            assert host in HOSTS, (sid, host, "host not on the list")
        if path is not None:
            assert isinstance(path, str) and PATH_RE.match(path) and "//" not in path, (sid, path)
            assert host is not None, (sid, "a path needs its host")
        if kind in ("house_page", "own_shop_row", "shop_page"):
            assert host is not None, (sid, kind, "needs a host")
        if kind == "owner_statement":
            assert host is None and path is None, (sid, kind)
        if kind == "shop_fixture":
            assert isinstance(fixture, str) and FIXTURE_RE.match(fixture), (sid, fixture)
            assert ".." not in fixture and (REPO / fixture).is_file(), (sid, fixture)
        else:
            assert fixture is None, (sid, fixture)


def test_v07_title_rows():
    """V07: every title row: verdict and reasons; a match rests only on house-page or
    owner facts for what the typed name does not state, holds the line words and no kind
    word; refusal reasons agree with the title's words; an open row says what it needs;
    (text, vendor) is unique per entry; a fixture-sourced text occurs verbatim in it."""
    _, data = _load()
    sources = _sources(data)
    fixture_cache = {}
    for entry in _entries(data):
        eid = entry.get("id")
        identity = entry.get("identity")
        isrc = entry.get("identity_sources")
        assert isinstance(identity, dict) and isinstance(isrc, dict), eid
        seen = set()
        for row in _titles(entry):
            text = row.get("text")
            verdict = row.get("verdict")
            reasons = row.get("reasons")
            basis = row.get("basis")
            needs = row.get("needs")
            refs = row.get("sources")
            assert isinstance(text, str), (eid, text)
            assert isinstance(reasons, list) and isinstance(basis, list), (eid, text)
            assert isinstance(needs, str) and isinstance(refs, list), (eid, text)
            pair = (text, row.get("vendor"))
            assert pair not in seen, (eid, "duplicate (text, vendor)", pair)
            seen.add(pair)
            assert refs, (eid, text, "a title row needs a source")
            assert len(refs) == len(set(refs)), (eid, text, refs)
            for ref in refs:
                assert ref in sources, (eid, text, ref)
            words = _words(text)
            if verdict == "match":
                assert len(reasons) == 1 and reasons[0] in MATCH_REASONS, (eid, text, reasons)
                assert needs == "", (eid, text)
                assert len(basis) == len(set(basis)), (eid, text, basis)
                for field in basis:
                    frefs = isrc.get(field)
                    assert isinstance(frefs, list), (eid, text, field, frefs)
                    strong = [
                        r for r in frefs if r in sources and sources[r].get("kind") in STRONG_KINDS
                    ]
                    assert strong, (eid, text, field, "a match basis needs a house page or the owner")
                if reasons[0] == "adds_own_house":
                    assert "house" in basis, (eid, text)
                    house_words = _words(identity.get("house"))
                    assert house_words and all(w in words for w in house_words), (eid, text)
                line_words = _words(identity.get("line"))
                assert line_words and all(w in words for w in line_words), (eid, text, "line words")
                kind_hits = sorted(set(words) & set(KIND_WORDS))
                assert not kind_hits, (eid, text, kind_hits)
            elif verdict == "refuse":
                assert reasons, (eid, text, "a refusal needs a reason")
                assert len(reasons) == len(set(reasons)), (eid, text, reasons)
                for reason in reasons:
                    assert reason in REFUSE_REASONS, (eid, text, reason)
                assert basis == [] and needs == "", (eid, text)
                if "oil_or_clone" in reasons:
                    assert "oil" in words, (eid, text)
                if "set_or_kit" in reasons:
                    assert set(words) & set(SET_WORDS), (eid, text)
                if "tester" in reasons:
                    assert "tester" in words, (eid, text)
            elif verdict == "open":
                assert reasons == [] and basis == [], (eid, text)
                assert needs.strip(), (eid, text, "an open row names what it needs")
            else:
                raise AssertionError("%s: unknown verdict %r" % (eid, verdict))
            for ref in refs:
                record = sources[ref]
                if record.get("kind") == "shop_fixture":
                    if ref not in fixture_cache:
                        fixture_cache[ref] = _fixture_strings(record.get("fixture"))
                    assert text in fixture_cache[ref], (eid, text, "not verbatim in", ref)


def test_v08_status():
    """V08: the stored status equals the one the rows give; a ready entry and any entry
    naming a house page point at a house_page source with a host and a path."""
    _, data = _load()
    sources = _sources(data)
    for entry in _entries(data):
        eid = entry.get("id")
        status = _computed_status(_titles(entry))
        assert entry.get("status") == status, (eid, entry.get("status"), status)
        house_page = entry.get("house_page")
        if status == "ready":
            assert isinstance(house_page, str), (eid, "a ready entry needs its house page")
        if house_page is not None:
            assert house_page in sources, (eid, house_page)
            record = sources[house_page]
            assert record.get("kind") == "house_page", (eid, house_page, record.get("kind"))
            assert record.get("host") and record.get("path"), (eid, house_page)
        if status == "open":
            assert entry.get("open"), (eid, "an open entry names what is missing")
        if entry.get("typed") is None:
            assert status == "open", (eid, "an entry with no typed text stays open")


def test_v09_addresses():
    """V09: host and path only. Every host is on the fixed list; outside the host, path
    and fixture fields of a source no string holds a scheme, "//", "www." or a host."""
    _, data = _load()
    sources = _sources(data)
    for sid, record in sources.items():
        host = record.get("host")
        if host is not None:
            assert host in HOSTS, (sid, host)
    for where, key, value in _strings(data):
        if key in ADDRESS_FIELDS and where.startswith("$.sources."):
            continue
        assert not URL_HINT_RE.search(value), (where, value)
        assert not HOSTLIKE_RE.search(value), (where, value)


def test_v10_no_personal_or_private_values():
    """V10: no row id (no store id, uuid or long number; no id-like key), no time of a
    request (no time of day, no timestamp key, no date outside seen_on and written_on),
    no email, no session-like id, no drive, home or note path, no file:line reference, no
    IPv4, no long hex run, none of the three public-text words."""
    _, data = _load()
    for where, key in _keys(data):
        assert not ID_KEY_RE.match(key), (where, key, "a row id key")
        assert not TIME_KEY_RE.search(key), (where, key, "a time key")
    for where, key, value in _strings(data):
        if key in DATE_FIELDS:
            assert _is_date(value), (where, value)
            continue
        assert not ISO_DATE_RE.search(value), (where, value, "a date outside the date fields")
        assert not TIME_RE.search(value), (where, value, "a time of day")
        assert not EMAIL_RE.search(value), (where, "an email")
        assert not DIGIT_RUN_RE.search(value), (where, value, "a long number")
        assert not UUID_RE.search(value), (where, value)
        assert not SESSION_RE.search(value), (where, value)
        assert not DRIVE_RE.search(value) and "\\" not in value, (where, value)
        assert not PRIVATE_PATH_RE.search(value), (where, value)
        assert not NOTE_REF_RE.search(value), (where, value, "a file:line reference")
        assert not IPV4_RE.search(value), (where, value)
        assert not HEX_RUN_RE.search(value), (where, value)
        assert not STORE_ID_RE.search(value), (where, value, "a store row id")
        assert not RULE_P_RE.search(value), (where, value)


def test_v11_no_price():
    """V11: no price, amount, currency, cost or stock key; no currency code or money sign
    next to a number; no number with two or three decimals."""
    _, data = _load()
    for where, key in _keys(data):
        assert not PRICE_KEY_RE.search(key), (where, key)
    for where, key, value in _strings(data):
        assert not CURRENCY_NUMBER_RE.search(value), (where, value)
        assert not MONEY_SIGN_RE.search(value), (where, value)
        assert not DECIMAL_PRICE_RE.search(value), (where, value)


def test_v12_text_encoding():
    """V12: every string is NFC with no control or format character; text other than a
    title or a typed name is ASCII (Arabic lives only there, as escapes in the file)."""
    _, data = _load()
    for where, key, value in _strings(data):
        assert unicodedata.is_normalized("NFC", value), (where, value)
        bad = [hex(ord(ch)) for ch in value if unicodedata.category(ch) in ("Cc", "Cf")]
        assert not bad, (where, bad)
        if key not in ("text", "typed"):
            assert value.isascii(), (where, value)
