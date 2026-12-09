# -*- coding: utf-8 -*-
"""R1b MATCHING REGRESSION SET: labelled pairs replayed against the store key and the live gate.

PYTEST_DONT_REWRITE: assertion rewriting is off in this module on purpose. A failing row
shows only its own message, and every message names row ids (i-NN, p-NNN), verdict words
and counts, never a brand or a title. Every test calls its row through _guarded with a
closure that takes no argument: for a private case any other exception becomes a bare
AssertionError raised outside the except block (no cause, no context), so no frame of the
final traceback holds the data, the raw bytes, a row or the file's path.

Two data files, one shape (schema "matching_pairs/1"):
  - tests/data/r1b_invented_pairs.json, the public sample: 20 invented rows. Every brand
    starts with the marker word "Testhouse" or "Testoil" (or is the Arabic transliteration
    of "Testhouse Alpha", or the placeholder word of i-18), every line name is made up,
    and `labelled_by` is "invented". These cases always run (CI included).
  - the private file, read from the path in the environment variable
    R1B_PRIVATE_PAIRS_PATH: the real labelled pairs (p-001 to p-349). It is not in the
    repository; without the variable, or without the file, every private case skips with
    a reason (two distinct reasons) and the path is never printed.

Each pair carries a label (same / different / unsure) and two frozen verdicts:
  verdict  kb_service.kb_product_id (app/services/kb_service.py:239-262) of the two sides:
           same_key (equal, not None), no_key (either None), other_key (otherwise);
  exact    price_service.is_exact_match (app/services/price_service.py:9062-9088) both ways
           on brand + " " + title, category "fragrances": match / refuse / one_way.
`known_wrong` lists the ids whose frozen verdict disagrees with a same / different label;
`exact_false_accept` lists the different ids whose exact is match. `switch_moves` maps each
named switch set (R09) to the sorted ids whose store verdict under it differs from the clean
one.

Rows (one helper per row holds every assertion, so a mutant can be handed to the helper):
  R01 present, no byte order mark, pure ASCII, valid JSON, top keys, one final newline
  R02 the _meta block           R03 rows and the two derived lists
  R04 the classes a row needs   R05 public text and the marker rule (invented only)
  R06 live store verdicts equal the frozen ones
  R07 no new wrong id (a different pair merged, or a same pair split)
  R08 ratchet: every known_wrong id is still wrong (an improvement fails until removed)
  R09 a freeze of what moves under three named switches, alone and together: per switch
      set, the ids whose verdict differs from the clean one equal _meta.switch_moves
      (price_service.py:3877-3889 normalize_words, spec_spine_service.py:203 _brand_axis,
      price_service.py:5458-5460 _identity_tokens_ps)
  R10 every row's live exact word equals the frozen one, and the live gate's accepted
      different pairs equal exact_false_accept

Replay rows clean the environment as tests/test_inc_m1b_match_fold.py:86-99 does: every
ENABLE_* name and WARMER_CONTEXT deleted, the descriptor memo cleared. No network, no
clock, no database, no file outside the two data files.
"""

import codecs
import contextlib
import datetime
import io
import json
import logging
import os
import re
import unicodedata
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
INVENTED_REL = "tests/data/r1b_invented_pairs.json"
INVENTED = REPO / "tests" / "data" / "r1b_invented_pairs.json"

PRIVATE_VAR = "R1B_PRIVATE_PAIRS_PATH"
PAIRS_CSV_SHA256 = "f9b45cc820fdaa97cad1a33386671bcadfcd83812f6036b29e82d9d8580c21bd"
SKIP_UNSET = (
    "R1B_PRIVATE_PAIRS_PATH unset: the real pairs are private by rule P (AM1 65); "
    "only the invented sample runs"
)
SKIP_ABSENT = (
    "R1B_PRIVATE_PAIRS_PATH set but the file is absent: the real pairs are private by "
    "rule P (AM1 65); only the invented sample runs"
)

CASES = ("invented", "private")
WHERE = {"invented": INVENTED_REL, "private": "the private pairs file"}
PART = {"invented": "R1b-invented", "private": "R1b-private"}
LABELLED_BY = {"invented": "invented", "private": "agent"}
N_ROWS = {"invented": 20, "private": 349}
ID_RE = {"invented": re.compile(r"^i-[0-9]{2}$"), "private": re.compile(r"^p-[0-9]{3}$")}
IDS = {
    "invented": ["i-%02d" % n for n in range(1, 21)],
    "private": ["p-%03d" % n for n in range(1, 350)],
}

META_KEYS = sorted(
    [
        "schema",
        "part",
        "written_on",
        "source",
        "label_map",
        "labels",
        "labelled_by",
        "n_rows",
        "env",
        "entry_points",
        "known_wrong",
        "exact_false_accept",
        "switch_moves",
    ]
)
SOURCE_KEYS = sorted(["file", "n_rows", "sha256"])
ROW_KEYS = sorted(["id", "kind", "round", "a", "b", "label", "found_by", "verdict", "exact"])
SIDE_KEYS = sorted(["brand", "title"])
SCHEMA = "matching_pairs/1"
LABEL_MAP = {"SAME": "same", "DIFF": "different", "UNSURE": "unsure"}
LABELS = ["same", "different", "unsure"]
ENV_WORDS = "every ENABLE_* unset"
ENTRY_POINTS = {"store": "kb_service.kb_product_id", "exact": "price_service.is_exact_match"}
SOURCE_FILE = "labelled_pairs.csv"
VERDICTS = ("same_key", "other_key", "no_key")
EXACTS = ("match", "refuse", "one_way")
CATEGORY = "fragrances"

INVENTED_KINDS = (
    "same_sizes_differ",
    "same_wording",
    "same_misspelt",
    "diff_concentration",
    "diff_flanker",
    "diff_gender",
    "diff_set",
    "same_tester",
    "diff_non_perfume",
    "diff_clone_oil",
    "same_clone_oil",
    "diff_other_house",
    "unsure",
    "diff_numbered",
    "same_entity",
    "same_dash_brand",
    "same_cross_script",
    "placeholder",
    "diff_roman",
    "diff_oil_vs_spray",
)
PRIVATE_KINDS = ("K1", "K2", "K3", "K4", "K5")
KINDS = {"invented": INVENTED_KINDS, "private": PRIVATE_KINDS}
ROUNDS = {"invented": (0,), "private": (1, 2, 3)}
PRIVATE_LABEL_COUNTS = {"different": 233, "same": 110, "unsure": 6}
PRIVATE_KIND_COUNTS = {"K1": 41, "K2": 2, "K3": 46, "K4": 5, "K5": 255}
NEEDED_KIND_SUFFIXES = ("sizes_differ", "clone_oil", "non_perfume", "cross_script", "dash_brand")

# The marker rule of R05: "Testhouse Alpha" in Arabic letters, built from code points so
# this module stays pure ASCII.
MARKERS = ("Testhouse", "Testoil")
ARABIC_TESTHOUSE_ALPHA = "".join(
    chr(c)
    for c in (0x062A, 0x0633, 0x062A, 0x0647, 0x0627, 0x0648, 0x0633, 0x20, 0x0623, 0x0644, 0x0641, 0x0627)
)
PLACEHOLDER_ROW = ("i-18", "Unknown")

# The named switches of R09 (each alone, then all together).
SWITCH_SETS = (
    {"ENABLE_EXACT_PRICE_GATE": "false"},
    {"ENABLE_VARIANT_DESCRIPTOR_AXES": "true"},
    {"ENABLE_NORMALIZE_WORDS_EMPTY_FIX": "true"},
    {
        "ENABLE_EXACT_PRICE_GATE": "false",
        "ENABLE_VARIANT_DESCRIPTOR_AXES": "true",
        "ENABLE_NORMALIZE_WORDS_EMPTY_FIX": "true",
    },
)


def _switch_label(flags):
    """The label of a switch set: NAME=value pairs in sorted order, joined by "+"."""
    return "+".join("%s=%s" % kv for kv in sorted(flags.items()))


SWITCH_LABELS = [_switch_label(flags) for flags in SWITCH_SETS]
SWITCH_MOVES_WHERE = "$._meta.switch_moves"

CONCENTRATION_RE = re.compile(
    r"\b(?:eau de parfum|eau de toilette|eau de cologne|extrait|parfum|edp|edt|edc)\b"
)
SIZE_RE = re.compile(r"\b([0-9]+) ?ml\b")

# R05: the public-text checks of tests/test_golden_identity_r1a.py (:663-728), copied.
URL_HINT_RE = re.compile(r"(?i)(https?:|ftp:|//|www\.)")
HOSTLIKE_RE = re.compile(
    r"(?i)\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\."
    r"(?:com|net|org|info|io|app|co|me|shop|store|online|eu|uk|sa|bh|ae|qa|kw|om|in|pk|tr)\b"
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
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
TEXT_KEYS = ("brand", "title")
DATE_FIELDS = ("written_on",)


# --------------------------------------------------------------------------- loading
def _raw(case):
    """The bytes of the case's file. The invented file missing is a failure that names the
    file (RED by absence); the private file missing is a skip that never prints the path."""
    if case == "invented":
        assert INVENTED.is_file(), INVENTED_REL + " is missing"
        return INVENTED.read_bytes()
    path = os.environ.get(PRIVATE_VAR, "")
    if not path.strip():
        pytest.skip(SKIP_UNSET)
    target = Path(path)
    if not target.is_file():
        pytest.skip(SKIP_ABSENT)
    failed = None
    try:
        return target.read_bytes()
    except OSError as exc:
        failed = type(exc).__name__
    # Raised outside the except block: no cause, no context, never the path.
    raise AssertionError("the private pairs file: unreadable (%s)" % failed)


def _guarded(case, fn):
    """Run one row. The invented case runs fn() as it is. For the private case a skip passes
    through; an AssertionError whose text starts with the private file's WHERE words keeps
    its text; anything else becomes a bare message naming only the exception type. The new
    AssertionError is raised after the except block has ended, so it carries no cause and no
    context, and the only frame left is this one (case, fn and two strings)."""
    if case != "private":
        return fn()
    text = None
    # While a private row runs, the code under test may not log or print either: a failing
    # test shows captured log records and captured output, and those could hold a title.
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return fn()
    except pytest.skip.Exception:
        raise
    except AssertionError as exc:
        message = str(exc)
        if message.startswith(WHERE["private"]):
            text = message
        else:
            text = WHERE["private"] + ": unexpected " + type(exc).__name__
    except BaseException as exc:  # noqa: BLE001 -- every exception is masked for the private case
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        text = WHERE["private"] + ": unexpected " + type(exc).__name__
    finally:
        logging.disable(previous)
    raise AssertionError(text)


def _decode(raw, case):
    """(text, data): no byte order mark, pure ASCII, valid JSON, an object at the top.
    The text has its line ends normalised (a CRLF checkout changes the bytes only)."""
    where = WHERE[case]
    assert not raw.startswith(codecs.BOM_UTF8), where + " starts with a byte order mark"
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise AssertionError(where + " is not pure ASCII") from None
    text = text.replace("\r\n", "\n")
    try:
        data = json.loads(text)
    except ValueError:
        raise AssertionError(where + " is not valid JSON") from None
    assert isinstance(data, dict), where + ": the top level is not an object"
    return text, data


def _data(case):
    return _decode(_raw(case), case)[1]


def _meta(data, case):
    meta = data.get("_meta")
    assert isinstance(meta, dict), WHERE[case] + ": _meta is not an object"
    return meta


def _pairs(data, case):
    pairs = data.get("pairs")
    assert isinstance(pairs, list), WHERE[case] + ": pairs is not a list"
    for n, pair in enumerate(pairs):
        assert isinstance(pair, dict), "%s: pair number %d is not an object" % (WHERE[case], n + 1)
        for side in ("a", "b"):
            assert isinstance(pair.get(side), dict), "%s: pair number %d: side %s is not an object" % (
                WHERE[case],
                n + 1,
                side,
            )
    return pairs


def _ids(case, values):
    """Row ids fit to print: anything that is not an id of the case is masked."""
    out = []
    for value in values:
        out.append(value if isinstance(value, str) and ID_RE[case].match(value) else "<not an id>")
    return out


def _show(case, values):
    """Schema words fit to print for the invented file; only a count for the private one."""
    values = sorted(str(v) for v in values)
    if case == "invented":
        return values
    return "%d value(s)" % len(values)


def _side_key(side):
    return tuple(
        unicodedata.normalize("NFC", side.get(k) if isinstance(side.get(k), str) else "").strip().casefold()
        for k in ("brand", "title")
    )


def _wrong(label, verdict):
    """A same pair not merged, or a different pair merged (spec 3.7); unsure is never wrong."""
    if label == "same":
        return verdict != "same_key"
    if label == "different":
        return verdict == "same_key"
    return False


def _klass(label, old, new):
    if label == "different" and new == "same_key":
        return "regression (over-merge)"
    if label == "same" and old == "same_key" and new != "same_key":
        return "regression (under-merge)"
    if label == "same" and new == "same_key":
        return "improvement"
    if label == "different" and old == "same_key":
        return "improvement"
    return "neutral"


def _derived(pairs):
    """(known_wrong, exact_false_accept) as the frozen verdicts and labels give them."""
    known = [p.get("id") for p in pairs if _wrong(p.get("label"), p.get("verdict"))]
    accept = [p.get("id") for p in pairs if p.get("label") == "different" and p.get("exact") == "match"]
    return known, accept


# ------------------------------------------------------------------- the code under test
def _apps():
    from app.services import kb_service, price_service

    return kb_service, price_service


def _clean(monkeypatch, **flags):
    """Delete every ENABLE_* name and WARMER_CONTEXT, set the given flags, clear the memo.
    The app modules are imported FIRST: their import chain runs load_dotenv(override=True)
    (app/services/extraction_service.py:5, reached through kb_service -> price_service;
    tests/conftest.py:16 loads it too), which must not re-set a flag after the deletion."""
    _, ps = _apps()
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name == "WARMER_CONTEXT":
            monkeypatch.delenv(name, raising=False)
    for name, value in flags.items():
        monkeypatch.setenv(name, value)
    ps._extract_variant_descriptor_cached.cache_clear()


def _verdict(kb, pair):
    ka = kb.kb_product_id(pair["a"].get("brand"), pair["a"].get("title"))
    kb_ = kb.kb_product_id(pair["b"].get("brand"), pair["b"].get("title"))
    if ka is None or kb_ is None:
        return "no_key"
    return "same_key" if ka == kb_ else "other_key"


def _exact(ps, pair):
    qa = "%s %s" % (pair["a"].get("brand"), pair["a"].get("title"))
    qb = "%s %s" % (pair["b"].get("brand"), pair["b"].get("title"))
    ab = bool(ps.is_exact_match(qa, qb, CATEGORY))
    ba = bool(ps.is_exact_match(qb, qa, CATEGORY))
    if ab and ba:
        return "match"
    if not ab and not ba:
        return "refuse"
    return "one_way"


def _live_verdicts(pairs):
    kb, _ = _apps()
    return {p.get("id"): _verdict(kb, p) for p in pairs}


# ------------------------------------------------------------------- one helper per row
def _check_r01(raw, case):
    where = WHERE[case]
    text, data = _decode(raw, case)
    assert sorted(data) == ["_meta", "pairs"], "%s: the top keys are not exactly _meta and pairs (%s)" % (
        where,
        _show(case, data),
    )
    assert text.endswith("\n"), where + " does not end with a newline"
    assert not text.endswith("\n\n"), where + " ends with more than one newline"


def _check_r02(data, case):
    where = WHERE[case]
    meta = _meta(data, case)
    pairs = _pairs(data, case)
    missing = sorted(set(META_KEYS) - set(meta))
    extra = sorted(set(meta) - set(META_KEYS))
    assert not missing and not extra, "%s: _meta keys differ: missing %s, extra %s" % (
        where,
        missing,
        _show(case, extra),
    )
    assert meta["schema"] == SCHEMA, where + ": _meta.schema is not " + SCHEMA
    assert meta["part"] == PART[case], where + ": _meta.part is not " + PART[case]
    assert meta["labelled_by"] == LABELLED_BY[case], where + ": _meta.labelled_by is not " + LABELLED_BY[case]
    assert meta["label_map"] == LABEL_MAP, where + ": _meta.label_map differs"
    assert meta["labels"] == LABELS, where + ": _meta.labels differs"
    assert meta["env"] == ENV_WORDS, where + ": _meta.env differs"
    assert meta["entry_points"] == ENTRY_POINTS, where + ": _meta.entry_points differs"
    written = meta["written_on"]
    ok_date = isinstance(written, str) and DATE_RE.match(written) is not None
    if ok_date:
        try:
            datetime.date.fromisoformat(written)
        except ValueError:
            ok_date = False
    assert ok_date, where + ": _meta.written_on is not a YYYY-MM-DD date"
    for name in ("known_wrong", "exact_false_accept"):
        value = meta[name]
        assert isinstance(value, list) and all(isinstance(v, str) for v in value), (
            "%s: _meta.%s is not a list of ids" % (where, name)
        )
    moves = meta["switch_moves"]
    assert isinstance(moves, dict), where + ": _meta.switch_moves is not an object"
    assert sorted(moves) == sorted(SWITCH_LABELS), "%s: _meta.switch_moves labels are not the four switch sets (%s)" % (
        where,
        _show(case, moves),
    )
    for label in SWITCH_LABELS:
        ids = moves[label]
        ok = (
            isinstance(ids, list)
            and all(isinstance(v, str) and ID_RE[case].match(v) for v in ids)
            and ids == sorted(set(ids))
        )
        assert ok, "%s: _meta.switch_moves[%s] is not a sorted list of ids of the file" % (where, label)
    source = meta["source"]
    if case == "invented":
        assert source is None, where + ": _meta.source is not null"
    else:
        assert isinstance(source, dict), where + ": _meta.source is not an object"
        assert sorted(source) == SOURCE_KEYS, where + ": _meta.source keys are not file, n_rows, sha256"
        assert source["file"] == SOURCE_FILE, where + ": _meta.source.file is not " + SOURCE_FILE
        assert source["n_rows"] == N_ROWS[case], where + ": _meta.source.n_rows is not %d" % N_ROWS[case]
        assert source["sha256"] == PAIRS_CSV_SHA256, where + ": _meta.source.sha256 is not the csv's sha256"
    n_meta = meta["n_rows"]
    assert type(n_meta) is int and n_meta == len(pairs) == N_ROWS[case], (
        "%s: n_rows (%s), the number of pairs (%d) and the expected %d differ"
        % (where, n_meta if type(n_meta) is int else "not an int", len(pairs), N_ROWS[case])
    )


def _check_r03(data, case):
    where = WHERE[case]
    meta = _meta(data, case)
    pairs = _pairs(data, case)
    bad_keys, bad_sides, bad_words, same_sides = [], [], [], []
    for n, pair in enumerate(pairs):
        pid = pair.get("id") if isinstance(pair.get("id"), str) else "pair number %d" % (n + 1)
        if sorted(pair) != ROW_KEYS:
            bad_keys.append(pid)
            continue
        for side in ("a", "b"):
            s = pair[side]
            if sorted(s) != SIDE_KEYS or not all(isinstance(s[k], str) and s[k].strip() for k in SIDE_KEYS):
                bad_sides.append("%s.%s" % (pid, side))
        words_ok = (
            pair["label"] in LABELS
            and pair["kind"] in KINDS[case]
            and pair["verdict"] in VERDICTS
            and pair["exact"] in EXACTS
            and type(pair["round"]) is int
            and pair["round"] in ROUNDS[case]
            and isinstance(pair["found_by"], list)
            and all(isinstance(v, str) for v in pair["found_by"])
            and (case != "invented" or pair["found_by"] == ["invented"])
        )
        if not words_ok:
            bad_words.append(pid)
        if _side_key(pair["a"]) == _side_key(pair["b"]):
            same_sides.append(pid)
    assert not bad_keys, "%s: rows whose keys differ from the shape: %s" % (where, _ids(case, bad_keys))
    assert not bad_sides, "%s: sides that are not a non-empty brand and title: %s" % (where, _ids(case, [s.split(".")[0] for s in bad_sides]))
    assert not bad_words, "%s: rows with an invalid label, kind, verdict, exact, round or found_by: %s" % (
        where,
        _ids(case, bad_words),
    )
    assert not same_sides, "%s: rows whose side a equals side b: %s" % (where, _ids(case, same_sides))
    ids = [p.get("id") for p in pairs]
    assert ids == IDS[case], "%s: the ids are not exactly %s to %s in order" % (where, IDS[case][0], IDS[case][-1])
    seen, dups = {}, []
    for pair in pairs:
        canon = tuple(sorted((_side_key(pair["a"]), _side_key(pair["b"]))))
        if canon in seen:
            dups.append("%s=%s" % (seen[canon], pair["id"]))
        else:
            seen[canon] = pair["id"]
    assert not dups, "%s: duplicate canonical pairs: %s" % (where, dups)
    if case == "private":
        counts = {label: sum(1 for p in pairs if p["label"] == label) for label in LABELS}
        assert counts == PRIVATE_LABEL_COUNTS, "%s: label counts %s, expected %s" % (
            where,
            counts,
            PRIVATE_LABEL_COUNTS,
        )
    known, accept = _derived(pairs)
    frozen_known = meta.get("known_wrong")
    frozen_accept = meta.get("exact_false_accept")
    assert frozen_known == known, "%s: known_wrong is not the disagreement of verdict and label: missing %s, extra %s" % (
        where,
        [i for i in known if i not in (frozen_known or [])],
        _ids(case, [i for i in (frozen_known or []) if i not in known]),
    )
    assert frozen_accept == accept, "%s: exact_false_accept is not the different ids with exact match: missing %s, extra %s" % (
        where,
        [i for i in accept if i not in (frozen_accept or [])],
        _ids(case, [i for i in (frozen_accept or []) if i not in accept]),
    )


def _norm_title(title):
    return " ".join(unicodedata.normalize("NFC", title).casefold().split())


def _only_concentration_differs(pair):
    a, b = pair["a"], pair["b"]
    if _norm_title(a["brand"]) != _norm_title(b["brand"]):
        return False
    ta, tb = _norm_title(a["title"]), _norm_title(b["title"])
    ca, cb = CONCENTRATION_RE.findall(ta), CONCENTRATION_RE.findall(tb)
    if not ca or not cb or ca == cb:
        return False
    rest_a = " ".join(CONCENTRATION_RE.sub(" ", ta).split())
    rest_b = " ".join(CONCENTRATION_RE.sub(" ", tb).split())
    return rest_a == rest_b


def _only_size_differs(pair):
    a, b = pair["a"], pair["b"]
    if _norm_title(a["brand"]) != _norm_title(b["brand"]):
        return False
    ta, tb = _norm_title(a["title"]), _norm_title(b["title"])
    sa, sb = SIZE_RE.findall(ta), SIZE_RE.findall(tb)
    if not sa or not sb or sa == sb:
        return False
    return " ".join(SIZE_RE.sub(" ", ta).split()) == " ".join(SIZE_RE.sub(" ", tb).split())


def _check_r04(data, case):
    where = WHERE[case]
    meta = _meta(data, case)
    pairs = _pairs(data, case)
    if case == "private":
        ids = [p.get("id") for p in pairs]
        assert ids == IDS["private"], where + ": the ids are not exactly p-001 to p-349"
        counts = {k: sum(1 for p in pairs if p.get("kind") == k) for k in PRIVATE_KINDS}
        assert counts == PRIVATE_KIND_COUNTS, "%s: kind counts %s, expected %s" % (where, counts, PRIVATE_KIND_COUNTS)
        return
    known = set(meta.get("known_wrong") or [])
    classes = {
        "a same pair with same_key that only the size separates (the under-merge control)": any(
            p.get("label") == "same" and p.get("verdict") == "same_key" and _only_size_differs(p) for p in pairs
        ),
        "a same pair in known_wrong": any(p.get("label") == "same" and p.get("id") in known for p in pairs),
        "a different pair that only the concentration separates, not merged": any(
            p.get("label") == "different" and p.get("verdict") != "same_key" and _only_concentration_differs(p)
            for p in pairs
        ),
        "a different pair refused by the live gate": any(
            p.get("label") == "different" and p.get("exact") == "refuse" for p in pairs
        ),
        "an unsure pair": any(p.get("label") == "unsure" for p in pairs),
        "a pair with the verdict no_key": any(p.get("verdict") == "no_key" for p in pairs),
    }
    for suffix in NEEDED_KIND_SUFFIXES:
        classes["the kind *" + suffix] = any(str(p.get("kind")).endswith(suffix) for p in pairs)
    empty = sorted(name for name, present in classes.items() if not present)
    assert not empty, "%s: classes a test row needs are empty: %s" % (where, empty)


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


def _check_r05(data):
    """The invented file only: the public-text checks of R1a and the marker rule."""
    where = INVENTED_REL
    for path, key in _keys(data):
        if path == SWITCH_MOVES_WHERE:
            # The four switch-set labels (R02 pins them exactly); "PRICE" in a switch name
            # is not a price key.
            assert key in SWITCH_LABELS, "%s: %s: not a switch-set label" % (where, path)
            continue
        assert not ID_KEY_RE.match(key), "%s: %s: a row id key" % (where, path)
        assert not TIME_KEY_RE.search(key), "%s: %s: a time key" % (where, path)
        assert not PRICE_KEY_RE.search(key), "%s: %s: a price key" % (where, path)
    for path, key, value in _strings(data):
        assert unicodedata.is_normalized("NFC", value), "%s: %s is not NFC" % (where, path)
        bad = [hex(ord(ch)) for ch in value if unicodedata.category(ch) in ("Cc", "Cf")]
        assert not bad, "%s: %s holds control or format characters %s" % (where, path, bad)
        if key not in TEXT_KEYS:
            assert value.isascii(), "%s: %s: non-ASCII outside a brand or a title" % (where, path)
        assert not URL_HINT_RE.search(value), "%s: %s: an address" % (where, path)
        assert not HOSTLIKE_RE.search(value), "%s: %s: a host" % (where, path)
        if key in DATE_FIELDS:
            continue
        for name, rx in (
            ("a date outside the date fields", ISO_DATE_RE),
            ("a time of day", TIME_RE),
            ("an email", EMAIL_RE),
            ("a long number", DIGIT_RUN_RE),
            ("a uuid", UUID_RE),
            ("a session-like id", SESSION_RE),
            ("a drive path", DRIVE_RE),
            ("a home or note path", PRIVATE_PATH_RE),
            ("a file:line reference", NOTE_REF_RE),
            ("an IPv4 address", IPV4_RE),
            ("a long hex run", HEX_RUN_RE),
            ("a store row id", STORE_ID_RE),
            ("a public-text word", RULE_P_RE),
            ("a currency next to a number", CURRENCY_NUMBER_RE),
            ("a money sign next to a number", MONEY_SIGN_RE),
            ("a number with two or three decimals", DECIMAL_PRICE_RE),
        ):
            assert not rx.search(value), "%s: %s: %s" % (where, path, name)
        assert "\\" not in value, "%s: %s: a backslash" % (where, path)
    unmarked = []
    for pair in _pairs(data, "invented"):
        for side in ("a", "b"):
            brand = pair[side].get("brand")
            ok = isinstance(brand, str) and (
                brand.startswith(MARKERS)
                or brand == ARABIC_TESTHOUSE_ALPHA
                or (pair.get("id"), brand) == PLACEHOLDER_ROW
            )
            if not ok:
                unmarked.append("%s.%s" % (pair.get("id"), side))
    assert not unmarked, "%s: brands without the marker word: %s" % (where, unmarked)


def _check_r06(data, case):
    where = WHERE[case]
    pairs = _pairs(data, case)
    live = _live_verdicts(pairs)
    moved = []
    for pair in pairs:
        pid, old = pair.get("id"), pair.get("verdict")
        new = live[pid]
        if new != old:
            moved.append("%s %s->%s %s" % (_ids(case, [pid])[0], old if old in VERDICTS else "?", new, _klass(pair.get("label"), old, new)))
    assert not moved, "%s: %d store verdicts moved: %s" % (where, len(moved), "; ".join(moved))


def _check_r07(data, case):
    where = WHERE[case]
    meta = _meta(data, case)
    pairs = _pairs(data, case)
    known = set(meta.get("known_wrong") or [])
    live = _live_verdicts(pairs)
    new_wrong = []
    for pair in pairs:
        pid = pair.get("id")
        if _wrong(pair.get("label"), live[pid]) and pid not in known:
            old = pair.get("verdict")
            new_wrong.append("%s %s->%s %s" % (_ids(case, [pid])[0], old if old in VERDICTS else "?", live[pid], _klass(pair.get("label"), old, live[pid])))
    assert not new_wrong, "%s: %d new wrong ids (not in known_wrong): %s" % (where, len(new_wrong), "; ".join(new_wrong))


def _check_r08(data, case):
    where = WHERE[case]
    meta = _meta(data, case)
    pairs = _pairs(data, case)
    live = _live_verdicts(pairs)
    wrong_now = {p.get("id") for p in pairs if _wrong(p.get("label"), live[p.get("id")])}
    fixed = [i for i in (meta.get("known_wrong") or []) if i not in wrong_now]
    assert not fixed, (
        "%s: %d known_wrong ids are no longer wrong (an improvement: remove them from known_wrong "
        "and re-pin): %s" % (where, len(fixed), _ids(case, fixed))
    )


def _switch_moves(pairs, monkeypatch):
    """{switch-set label: sorted ids whose live store verdict under that set differs from
    the clean one}. The environment is clean again on return. The verdict tool writes it."""
    _clean(monkeypatch)
    base = _live_verdicts(pairs)
    moves = {}
    for flags in SWITCH_SETS:
        _clean(monkeypatch, **flags)
        live = _live_verdicts(pairs)
        moves[_switch_label(flags)] = sorted(pid for pid in base if live[pid] != base[pid])
    _clean(monkeypatch)
    return moves


def _check_r09(data, case, monkeypatch):
    """A freeze of what moves: per switch set, the live moving ids equal the frozen list. A
    new moving id fails (the switch now changes a verdict it did not); a lost one fails
    (ratchet: re-pin switch_moves)."""
    where = WHERE[case]
    meta = _meta(data, case)
    pairs = _pairs(data, case)
    frozen = meta.get("switch_moves")
    frozen = frozen if isinstance(frozen, dict) else {}
    live = _switch_moves(pairs, monkeypatch)
    moved = []
    for label in SWITCH_LABELS:
        was = frozen.get(label) if isinstance(frozen.get(label), list) else []
        new = [i for i in live[label] if i not in was]
        lost = [i for i in was if i not in live[label]]
        if new or lost:
            moved.append(
                "%s: %d new moving ids %s, %d lost %s"
                % (label, len(new), _ids(case, new), len(lost), _ids(case, lost))
            )
    assert not moved, "%s: the moves under the named switches differ from switch_moves: %s" % (
        where,
        " | ".join(moved),
    )


def _check_r10(data, case):
    where = WHERE[case]
    meta = _meta(data, case)
    pairs = _pairs(data, case)
    _, ps = _apps()
    words = {p.get("id"): _exact(ps, p) for p in pairs}
    changed = [
        "%s %s->%s" % (_ids(case, [p.get("id")])[0], p.get("exact") if p.get("exact") in EXACTS else "?", words[p.get("id")])
        for p in pairs
        if words[p.get("id")] != p.get("exact")
    ]
    assert not changed, "%s: %d live exact words differ from the frozen ones: %s" % (
        where,
        len(changed),
        "; ".join(changed),
    )
    live = [p.get("id") for p in pairs if p.get("label") == "different" and words[p.get("id")] == "match"]
    frozen = meta.get("exact_false_accept") or []
    new = [i for i in live if i not in frozen]
    lost = [i for i in frozen if i not in live]
    assert not new and not lost, (
        "%s: the live gate's accepted different pairs moved: new accepts (regression) %s, "
        "lost accepts (ratchet: remove them from exact_false_accept) %s" % (where, _ids(case, new), _ids(case, lost))
    )


# ------------------------------------------------------------------------------ the rows
# Every row runs through _guarded with a closure that takes no argument, so no frame of a
# private failure's traceback holds the data, the raw bytes, a row or the path.
def _replay(case, monkeypatch, check):
    """Load, clean the environment, run one replay helper: (data, case)."""
    data = _data(case)
    _clean(monkeypatch)
    check(data, case)


@pytest.mark.parametrize("case", CASES)
def test_r01_present_ascii_json(case):
    _guarded(case, lambda: _check_r01(_raw(case), case))


@pytest.mark.parametrize("case", CASES)
def test_r02_meta(case):
    _guarded(case, lambda: _check_r02(_data(case), case))


@pytest.mark.parametrize("case", CASES)
def test_r03_rows_and_consistency(case):
    _guarded(case, lambda: _check_r03(_data(case), case))


@pytest.mark.parametrize("case", CASES)
def test_r04_coverage(case):
    _guarded(case, lambda: _check_r04(_data(case), case))


def test_r05_public_text():
    _guarded("invented", lambda: _check_r05(_data("invented")))


@pytest.mark.parametrize("case", CASES)
def test_r06_store_verdicts_freeze(case, monkeypatch):
    _guarded(case, lambda: _replay(case, monkeypatch, _check_r06))


@pytest.mark.parametrize("case", CASES)
def test_r07_no_regression(case, monkeypatch):
    _guarded(case, lambda: _replay(case, monkeypatch, _check_r07))


@pytest.mark.parametrize("case", CASES)
def test_r08_ratchet(case, monkeypatch):
    _guarded(case, lambda: _replay(case, monkeypatch, _check_r08))


@pytest.mark.parametrize("case", CASES)
def test_r09_verdicts_invariant_under_named_switches(case, monkeypatch):
    _guarded(case, lambda: _check_r09(_data(case), case, monkeypatch))


@pytest.mark.parametrize("case", CASES)
def test_r10_live_gate_diff_baseline(case, monkeypatch):
    _guarded(case, lambda: _replay(case, monkeypatch, _check_r10))
