"""INC-SEENb: under apply a run of failed offer updates in a row ends the writer's call as before the
seen guard; off and the count-only mode are unchanged, and there is no new switch.

Under apply, the offer writer (scripts/kb_seed_common.py, KbWriter.offers) counts the failed updates IN A
ROW on the writer object, across its calls; the ingest job's path (app/services/kb_ingest.py,
_offer_rows_changed with catch) counts them within one call. A touched, a stale or an unread answer sets
the count back to 0; nothing else does (not the end of a call, not the raise). When a failure brings the
count to SEEN_FAIL_RUN (5, a module constant in each file) or above, no further update of that call is
sent and that failure's own error is raised, so the caller's own handler acts as it does for any raising
write: while the store keeps failing, every later call on the same writer ends at its first failed
update. The counts line of each call is still written once: failed counts that call's failed rows, lost
its re-observed rows that were not sent.

RED rows (test_inc_seenb_rNN_*) fail before the change on an AssertionError inside their body: a new name
is read with getattr and asserted, and a call that does not end where it must is caught and asserted.
CONTROL rows (test_inc_seenb_cNN_*) pass before and after the change.

Hermetic: the stand-ins of tests/test_inc_seen_offer_writer.py are borrowed by importing that module
(SeenClient, SeenKbClient, their store model and helpers); a refusing hook raises one exception object per
refused row so a row can tell which error reached the caller. No request leaves a row and no row needs a
database. Every switch is set inside the row. Every key and host is invented, under example.test.
"""
import ast
import hashlib
import logging
import types

import pytest

from tests import test_inc_seen_offer_writer as seen

#: the operator's number for a run of failed updates in a row.
RUN = 5
#: sha256 (first 16 hex) of tests/test_inc_seen_offer_writer.py with CR LF folded to LF, as merged.
MERGED_ROWS_SHA16 = "c6ef4621f1a82001"
#: the two code files that hold the bound.
BOUND_FILES = ("scripts/kb_seed_common.py", "app/services/kb_ingest.py")
#: reads of the environment and calls of the mode helpers per code file, as before the change.
SETTING_READS = {"scripts/kb_seed_common.py": 5, "app/services/kb_ingest.py": 7}
#: the mode helpers of the two code files.
MODE_HELPERS = ("run_mode", "key_mode", "offer_seen_mode")


class RunRefused(RuntimeError):
    """An update the stand-in store refuses; one object per refused row."""


# ---------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------

def _catch(fn):
    """The exception object ``fn`` raises, else None."""
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - the row asserts on the object
        return exc
    return None


def _w_eq(i):
    return ("eq", ("variant_id", seen._vid(i)), {})


def _i_eq(i):
    return ["eq", ["variant_id", seen._vid(i)], {}]


def _writer_refuser(refuse, raised):
    def hook(q):
        if q.table != seen.OFFERS or q.kind() != "update":
            return False
        for i in refuse:
            if _w_eq(i) in q.ops:
                exc = RunRefused("refused row %d" % i)
                raised.append(exc)
                raise exc
        return False
    return hook


def _ingest_refuser(refuse, raised):
    def hook(e):
        if e["table"] != seen.OFFERS or e["op"] != "update":
            return False
        for i in refuse:
            if _i_eq(i) in e["filters"]:
                exc = RunRefused("refused row %d" % i)
                raised.append(exc)
                raise exc
        return False
    return hook


def _stored_rows(n, stale=()):
    """Stored rows 0..n-1 seen a day earlier; a row in ``stale`` holds a later time (its update is stale)."""
    return [seen._stored(i, -1440, 120 if i in stale else -1440) for i in range(n)]


def _offers(indices):
    return [seen._offer(i, 0) for i in indices]


def _writer_client(n, refuse, raised, *, stale=(), unread=(), check=True):
    answer = None
    if unread:
        def answer(q, data):
            return None if any(_w_eq(i) in q.ops for i in unread) else data
    return seen.SeenClient(_stored_rows(n, stale), fail=_writer_refuser(refuse, raised), answer=answer,
                           check=check)


def _ingest_client(n, refuse, raised, *, stale=(), unread=(), check=True):
    answer = None
    if unread:
        def answer(e, data):
            return None if any(_i_eq(i) in e["filters"] for i in unread) else data
    return seen.SeenKbClient({seen.OFFERS: _stored_rows(n, stale)}, fail=_ingest_refuser(refuse, raised),
                             answer=answer, check=check)


def _writer_sent(client):
    """The variant ids of the offer updates the writer executed, in order (a refused one included)."""
    return [a[1] for q in client.updates() for name, a, _k in q.ops if name == "eq" and a[0] == "variant_id"]


def _ingest_sent(client):
    return [f[1][1] for o in client.ops if o["table"] == seen.OFFERS and o["op"] == "update"
            for f in o["filters"] if f[0] == "eq" and f[1][0] == "variant_id"]


def _vids(indices):
    return [seen._vid(i) for i in indices]


def _ingest_call(client, rows, **kw):
    """kb_ingest's insert then its re-observation function as run_job (``mode``, ``catch``) or the
    operator's route (no keyword) calls it."""
    ki, kb = seen._ingest(), seen._kb()
    returned = ki._insert_ignore(client, seen.OFFERS, rows, tuple(kb.KB_OFFER_OBSERVATION_KEY))
    counts = {"offer_updates": 0}
    exc = _catch(lambda: ki._offer_rows_changed(client, kb, rows, returned, counts, **kw))
    return counts, exc


def _warned(prefix, *names):
    return [(logging.WARNING, "%s offer_update_failed (%s)" % (prefix, name)) for name in names]


def _seen_lines_one(caplog, prefix):
    """The counts lines of one prefix (the merged helper)."""
    return seen._seen_lines(caplog, prefix)


@pytest.fixture(autouse=True)
def _app_first():
    """The app is loaded before a row's own set-up: its first import in a session loads the environment file
    and sets logging up anew, which would drop a log capture that had started before it."""
    import app.main  # noqa: F401

    yield


def _apply(monkeypatch, caplog):
    seen._clean(monkeypatch)
    seen._mode(monkeypatch, "apply")
    caplog.set_level(logging.INFO)


# ---------------------------------------------------------------------------------------------------------
# RED rows: five in a row end the call
# ---------------------------------------------------------------------------------------------------------

def test_inc_seenb_r01_writer_five_in_a_row_end_the_call(monkeypatch, caplog):
    """Seven re-observed rows, every update refused: the fifth failure ends the call; the sixth update is not
    sent; the error that reaches the caller is the fifth's own; one counts line; five WARNINGS."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _writer_client(7, range(7), raised)
    exc = _catch(lambda: seen._writer(client).offers(_offers(range(7))))
    assert exc is not None, "the call did not end after five failed updates in a row"
    assert exc is raised[RUN - 1], "the error that reached the caller is not the fifth failure's own"
    assert _writer_sent(client) == _vids(range(RUN)), "updates sent after the run ended"
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=7, failed=5,
                                                               lost=2)]
    assert seen._warnings(caplog, seen.WRITER) == _warned(seen.WRITER, *["RunRefused"] * RUN)
    assert [client.row(i)["last_seen"] for i in range(7)] == [seen._iso(-1440)] * 7, "a stored row moved"


def test_inc_seenb_r02_ingest_five_in_a_row_end_the_call(monkeypatch, caplog):
    """The ingest job's path (mode apply, catch): the same seven refused rows end at the fifth."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _ingest_client(7, range(7), raised)
    counts, exc = _ingest_call(client, _offers(range(7)), mode="apply", catch=True)
    assert exc is not None, "the call did not end after five failed updates in a row"
    assert exc is raised[RUN - 1], "the error that reached the caller is not the fifth failure's own"
    assert _ingest_sent(client) == _vids(range(RUN)), "updates sent after the run ended"
    assert counts == {"offer_updates": 0}, counts
    assert _seen_lines_one(caplog, seen.INGEST) == [seen._line(seen.INGEST, "apply", reobserved=7, failed=5,
                                                               lost=2)]
    assert seen._warnings(caplog, seen.INGEST) == _warned(seen.INGEST, *["RunRefused"] * RUN)


def test_inc_seenb_r03_writer_counts_and_line_at_the_end(monkeypatch, caplog):
    """Two touched rows, then five refused, then three not sent: the line says updated 2, failed 5, lost 3,
    and the writer's own counts carry what happened before the end."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _writer_client(10, range(2, 7), raised)
    writer = seen._writer(client)
    exc = _catch(lambda: writer.offers(_offers(range(10))))
    assert exc is not None, "the call did not end after five failed updates in a row"
    assert exc is raised[-1] and len(raised) == RUN, "the error that reached the caller"
    assert _writer_sent(client) == _vids(range(7)), "updates sent after the run ended"
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=10, updated=2,
                                                               failed=5, lost=3)]
    names = ("kb_offers_sent", "offer_updates", "offer_stale", "offer_failed")
    assert {k: writer.counts.get(k, 0) for k in names} == {
        "kb_offers_sent": 10, "offer_updates": 2, "offer_stale": 0, "offer_failed": 5}, "the writer's counts"
    assert [client.row(i)["last_seen"] for i in (0, 1, 7)] == [seen._iso(0), seen._iso(0), seen._iso(-1440)]


def test_inc_seenb_r04_ingest_counts_and_line_at_the_end(monkeypatch, caplog):
    """The ingest path: two touched, five refused, three not sent; offer_updates 2; one line."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _ingest_client(10, range(2, 7), raised)
    counts, exc = _ingest_call(client, _offers(range(10)), mode="apply", catch=True)
    assert exc is not None, "the call did not end after five failed updates in a row"
    assert exc is raised[-1] and len(raised) == RUN, "the error that reached the caller"
    assert _ingest_sent(client) == _vids(range(7)), "updates sent after the run ended"
    assert counts == {"offer_updates": 2}, counts
    assert _seen_lines_one(caplog, seen.INGEST) == [seen._line(seen.INGEST, "apply", reobserved=10, updated=2,
                                                               failed=5, lost=3)]
    assert len(seen._warnings(caplog, seen.INGEST)) == RUN


# ---------------------------------------------------------------------------------------------------------
# RED rows: a touched, stale or unread answer sets the count back
# ---------------------------------------------------------------------------------------------------------
# Twelve rows: 0..3 refused, row 4 answers (touched, stale or unread), 5..9 refused, 10 and 11 not sent.
# With the count set back the call ends at row 9; without it, it would end at row 5.

RESET_REFUSE = (0, 1, 2, 3, 5, 6, 7, 8, 9)
RESET_KINDS = {"touched": ({}, {"updated": 1}), "stale": ({"stale": (4,)}, {"stale": 1}),
               "unread": ({"unread": (4,)}, {"unread": 1})}


def _writer_reset(monkeypatch, caplog, kind):
    _apply(monkeypatch, caplog)
    world, want = RESET_KINDS[kind]
    raised = []
    client = _writer_client(12, RESET_REFUSE, raised, **world)
    exc = _catch(lambda: seen._writer(client).offers(_offers(range(12))))
    assert exc is not None, (kind, "the call did not end at the second run of five")
    assert _writer_sent(client) == _vids(range(10)), (kind, "the run did not start again after the answer")
    assert exc is raised[-1] and len(raised) == 9, (kind, "the error that reached the caller")
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=12, failed=9,
                                                               lost=2, **want)], kind
    assert len(seen._warnings(caplog, seen.WRITER)) == 9, kind


def _ingest_reset(monkeypatch, caplog, kind):
    _apply(monkeypatch, caplog)
    world, want = RESET_KINDS[kind]
    raised = []
    client = _ingest_client(12, RESET_REFUSE, raised, **world)
    counts, exc = _ingest_call(client, _offers(range(12)), mode="apply", catch=True)
    assert exc is not None, (kind, "the call did not end at the second run of five")
    assert _ingest_sent(client) == _vids(range(10)), (kind, "the run did not start again after the answer")
    assert exc is raised[-1] and len(raised) == 9, (kind, "the error that reached the caller")
    assert counts == {"offer_updates": want.get("updated", 0)}, (kind, counts)
    assert _seen_lines_one(caplog, seen.INGEST) == [seen._line(seen.INGEST, "apply", reobserved=12, failed=9,
                                                               lost=2, **want)], kind
    assert len(seen._warnings(caplog, seen.INGEST)) == 9, kind


def test_inc_seenb_r05_writer_touched_answer_sets_count_back(monkeypatch, caplog):
    _writer_reset(monkeypatch, caplog, "touched")


def test_inc_seenb_r06_writer_stale_answer_sets_count_back(monkeypatch, caplog):
    _writer_reset(monkeypatch, caplog, "stale")


def test_inc_seenb_r07_writer_unread_answer_sets_count_back(monkeypatch, caplog):
    _writer_reset(monkeypatch, caplog, "unread")


def test_inc_seenb_r08_ingest_touched_answer_sets_count_back(monkeypatch, caplog):
    _ingest_reset(monkeypatch, caplog, "touched")


def test_inc_seenb_r09_ingest_stale_answer_sets_count_back(monkeypatch, caplog):
    _ingest_reset(monkeypatch, caplog, "stale")


def test_inc_seenb_r10_ingest_unread_answer_sets_count_back(monkeypatch, caplog):
    _ingest_reset(monkeypatch, caplog, "unread")


# ---------------------------------------------------------------------------------------------------------
# RED rows: a time the guard cannot use is a failure of the run
# ---------------------------------------------------------------------------------------------------------
# Rows 0..2 refused, row 3 a time that does not parse (ValueError), row 4 a time at the edge of the range
# (OverflowError), row 5 not sent. The error that reaches the caller is row 4's OverflowError.

def _bad_rows():
    rows = _offers(range(6))
    rows[3]["last_seen"] = seen.BAD_TIMES[0][0]
    rows[4]["last_seen"] = seen.BAD_TIMES[2][0]
    return rows


def test_inc_seenb_r11_writer_bad_time_counts_in_the_run(monkeypatch, caplog):
    _apply(monkeypatch, caplog)
    raised = []
    client = _writer_client(6, (0, 1, 2), raised, check=False)
    exc = _catch(lambda: seen._writer(client).offers(_bad_rows()))
    assert exc is not None, "the call did not end after five failures in a row"
    assert type(exc).__name__ == "OverflowError", type(exc).__name__
    assert _writer_sent(client) == _vids(range(3)), "the requests sent"
    assert seen._warnings(caplog, seen.WRITER) == _warned(seen.WRITER, "RunRefused", "RunRefused", "RunRefused",
                                                          "ValueError", "OverflowError")
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=6, failed=5,
                                                               lost=1)]
    assert client.row(5)["last_seen"] == seen._iso(-1440), "the row after the end moved"


def test_inc_seenb_r12_ingest_bad_time_counts_in_the_run(monkeypatch, caplog):
    _apply(monkeypatch, caplog)
    raised = []
    client = _ingest_client(6, (0, 1, 2), raised, check=False)
    counts, exc = _ingest_call(client, _bad_rows(), mode="apply", catch=True)
    assert exc is not None, "the call did not end after five failures in a row"
    assert type(exc).__name__ == "OverflowError", type(exc).__name__
    assert _ingest_sent(client) == _vids(range(3)), "the requests sent"
    assert counts == {"offer_updates": 0}, counts
    assert seen._warnings(caplog, seen.INGEST) == _warned(seen.INGEST, "RunRefused", "RunRefused", "RunRefused",
                                                          "ValueError", "OverflowError")
    assert _seen_lines_one(caplog, seen.INGEST) == [seen._line(seen.INGEST, "apply", reobserved=6, failed=5,
                                                               lost=1)]


# ---------------------------------------------------------------------------------------------------------
# RED rows: what the count is, and the caller's handler
# ---------------------------------------------------------------------------------------------------------

def test_inc_seenb_r13_writer_new_key_between_failures_keeps_count(monkeypatch, caplog):
    """A new key's insert is not an update: it never enters the run and is not counted lost."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _writer_client(6, range(6), raised)
    rows = _offers((0, 1)) + _offers((20,)) + _offers((2, 3, 4, 5))
    exc = _catch(lambda: seen._writer(client).offers(rows))
    assert exc is not None, "the call did not end after five failed updates in a row"
    assert exc is raised[RUN - 1], "the error that reached the caller"
    assert _writer_sent(client) == _vids(range(RUN)), "updates sent after the run ended"
    assert client.row(20)["last_seen"] == seen._iso(0), "the new key was not inserted"
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=6, failed=5,
                                                               lost=1)]


def test_inc_seenb_r14_writer_count_kept_across_calls(monkeypatch, caplog):
    """The count is the writer's: on the SAME writer a second call goes on counting (four failures in the
    first call, so the second call's first failure is the fifth in a row and ends it); a NEW writer starts
    at 0 (four failures in a row end nothing)."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _writer_client(12, range(12), raised)
    writer = seen._writer(client)
    first = _catch(lambda: writer.offers(_offers(range(4))))
    assert first is None, "four failures ended the call"
    second = _catch(lambda: writer.offers(_offers(range(4, 8))))
    assert second is not None, "the second call on the same writer did not end at its first failure"
    assert second is raised[RUN - 1] and len(raised) == RUN, "the error that reached the caller"
    out = []
    third = _catch(lambda: out.append(seen._writer(client).offers(_offers(range(8, 12)))))
    assert third is None, "a new writer did not start its count at 0"
    assert out == [0], out
    assert _writer_sent(client) == _vids(range(RUN)) + _vids(range(8, 12)), "the requests of the three calls"
    assert _seen_lines_one(caplog, seen.WRITER) == [
        seen._line(seen.WRITER, "apply", reobserved=4, failed=4),
        seen._line(seen.WRITER, "apply", reobserved=4, failed=1, lost=3),
        seen._line(seen.WRITER, "apply", reobserved=4, failed=4)]
    assert len(seen._warnings(caplog, seen.WRITER)) == 9


def test_inc_seenb_r15_walker_host_write_ends_as_a_raising_write(monkeypatch, caplog):
    """The walker's host write: the raise reaches its own handler, which logs the host's write as failed
    once (as for any raising write) and goes on."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _writer_client(7, range(7), raised)
    walk = types.SimpleNamespace(host=seen.SHOP_A, product_rows={}, variant_rows={},
                                 offer_rows=_offers(range(7)))
    exc = _catch(lambda: seen._walker()._write_host(seen._writer(client), walk))
    assert exc is None, "the host write raised past its own handler"
    failed = [r for r in caplog.records if r.getMessage().endswith("write failed (RunRefused)")]
    assert len(failed) == 1, "host-level write failures: %d" % len(failed)
    assert _writer_sent(client) == _vids(range(RUN)), "updates sent after the run ended"


def test_inc_seenb_r16_bound_constant_in_both_files(monkeypatch):
    """SEEN_FAIL_RUN = 5 in each of the two files (a module constant; the ingest module does not import the
    script)."""
    seen._clean(monkeypatch)
    common, ki = seen._common(), seen._ingest()
    a = getattr(common, "SEEN_FAIL_RUN", None)
    b = getattr(ki, "SEEN_FAIL_RUN", None)
    assert a is not None, "kb_seed_common.SEEN_FAIL_RUN is missing (INC-SEENb not built)"
    assert b is not None, "kb_ingest.SEEN_FAIL_RUN is missing (INC-SEENb not built)"
    assert type(a) is int and a == RUN, a
    assert type(b) is int and b == RUN, b
    assert a == b
    for rel in BOUND_FILES:
        tree = ast.parse((seen.ROOT / rel).read_text(encoding="utf-8"))
        hits = []
        for node in tree.body:
            targets = node.targets if isinstance(node, ast.Assign) else (
                [node.target] if isinstance(node, ast.AnnAssign) else [])
            if any(isinstance(t, ast.Name) and t.id == "SEEN_FAIL_RUN" for t in targets):
                hits.append(node)
        assert len(hits) == 1, (rel, "module-level assignments", len(hits))
        value = hits[0].value
        assert isinstance(value, ast.Constant) and value.value == RUN, (rel, "not the literal 5")
    tree = ast.parse((seen.ROOT / BOUND_FILES[1]).read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
    assert not [n for n in names if "kb_seed_common" in n], "the ingest module imports the script"


# ---------------------------------------------------------------------------------------------------------
# RED rows: the writer's count across its calls
# ---------------------------------------------------------------------------------------------------------

def test_inc_seenb_r17_writer_after_the_bound_next_call_ends_at_first_failure(monkeypatch, caplog):
    """Five in a row end the first call; the store keeps failing, so the NEXT call on the same writer ends at
    its first failed update: one update sent, failed 1, lost the rest, that update's own error raised, one
    counts line and one WARNING for that call."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _writer_client(10, range(10), raised)
    writer = seen._writer(client)
    first = _catch(lambda: writer.offers(_offers(range(7))))
    assert first is not None and first is raised[RUN - 1], "the first call did not end at the fifth failure"
    caplog.clear()
    second = _catch(lambda: writer.offers(_offers(range(7, 10))))
    assert second is not None, "the next call did not end at its first failed update"
    assert second is raised[-1] and len(raised) == RUN + 1, "the error that reached the caller"
    assert _writer_sent(client) == _vids(range(RUN)) + _vids((7,)), "updates sent after the call ended"
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=3, failed=1,
                                                               lost=2)]
    assert seen._warnings(caplog, seen.WRITER) == _warned(seen.WRITER, "RunRefused")
    assert [client.row(i)["last_seen"] for i in range(7, 10)] == [seen._iso(-1440)] * 3, "a stored row moved"


def _writer_after_bound(monkeypatch, caplog, kind):
    """Call 1: rows 0..4 refused (ends at the fifth). Call 2: row 5 answers (touched, stale or unread), rows
    6..9 refused: four in a row end nothing. Call 3: row 10 refused, the fifth in a row since the answer."""
    _apply(monkeypatch, caplog)
    world = {"touched": {}, "stale": {"stale": (5,)}, "unread": {"unread": (5,)}}[kind]
    want = RESET_KINDS[kind][1]
    raised = []
    client = _writer_client(11, [i for i in range(11) if i != 5], raised, **world)
    writer = seen._writer(client)
    first = _catch(lambda: writer.offers(_offers(range(5))))
    assert first is not None and first is raised[RUN - 1], (kind, "the first call did not end at the fifth")
    caplog.clear()
    out = []
    second = _catch(lambda: out.append(writer.offers(_offers(range(5, 10)))))
    assert second is None, (kind, "four failures after a good answer ended the call")
    assert out == [want.get("updated", 0)], (kind, out)
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=5, failed=4,
                                                               **want)], kind
    third = _catch(lambda: writer.offers(_offers((10,))))
    assert third is not None and third is raised[-1], (kind, "the fifth failure after the answer did not end")
    assert len(raised) == RUN + 5, (kind, len(raised))
    assert _writer_sent(client) == _vids(range(11)), (kind, "the requests of the three calls")


def test_inc_seenb_r18_writer_touched_answer_after_the_bound(monkeypatch, caplog):
    _writer_after_bound(monkeypatch, caplog, "touched")


def test_inc_seenb_r19_writer_stale_answer_after_the_bound(monkeypatch, caplog):
    _writer_after_bound(monkeypatch, caplog, "stale")


def test_inc_seenb_r20_writer_unread_answer_after_the_bound(monkeypatch, caplog):
    _writer_after_bound(monkeypatch, caplog, "unread")


def test_inc_seenb_r21_writer_one_offer_per_call(monkeypatch, caplog):
    """The enrichment job's shape: one writer, ONE offer per call. Four failed calls return as merged; a good
    call sets the count back and four more failed calls return; the next failed offer is the fifth in a row
    and raises; the call after it raises at once; a good call closes it again."""
    _apply(monkeypatch, caplog)
    good = (4, 11)
    raised = []
    client = _writer_client(13, [i for i in range(13) if i not in good], raised)
    writer = seen._writer(client)
    ends = []
    for i in range(13):
        out = []
        exc = _catch(lambda w=writer, k=i, o=out: o.append(w.offers(_offers((k,)))))
        if exc is not None:
            assert exc is raised[-1], (i, "the error that reached the caller")
            ends.append(i)
        else:
            assert out == [1 if i in good else 0], (i, out)
    assert ends == [9, 10], ("the calls that raised", ends)
    assert _writer_sent(client) == _vids(range(13)), "one update per call"
    assert _seen_lines_one(caplog, seen.WRITER) == [
        seen._line(seen.WRITER, "apply", reobserved=1, **({"updated": 1} if i in good else {"failed": 1}))
        for i in range(13)]
    assert len(seen._warnings(caplog, seen.WRITER)) == 11


def test_inc_seenb_r22_walker_two_hosts_one_writer(monkeypatch, caplog):
    """The walker writes host after host with one writer: the first host's write ends normally with three
    failures in a row at its end; the second host's second failed update is the fifth in a row: that write
    ends there (the rest of that host not sent) and the host handler logs it once."""
    _apply(monkeypatch, caplog)
    raised = []
    stored = [seen._stored(i, -1440, -1440) for i in range(6)] + [
        seen._stored(i, -1440, -1440, merchant=seen.SHOP_B) for i in range(6, 11)]
    client = seen.SeenClient(stored, fail=_writer_refuser(range(3, 11), raised))
    writer = seen._writer(client)
    walks = (
        types.SimpleNamespace(host=seen.SHOP_A, product_rows={}, variant_rows={}, offer_rows=_offers(range(6))),
        types.SimpleNamespace(host=seen.SHOP_B, product_rows={}, variant_rows={},
                              offer_rows=[seen._offer(i, 0, merchant=seen.SHOP_B) for i in range(6, 11)]),
    )
    walker = seen._walker()
    for walk in walks:
        exc = _catch(lambda w=walk: walker._write_host(writer, w))
        assert exc is None, "a host write raised past its own handler"
    failed = [r for r in caplog.records if r.getMessage().endswith("write failed (RunRefused)")]
    assert len(failed) == 1, "host-level write failures: %d" % len(failed)
    assert len(raised) == RUN, len(raised)
    assert _writer_sent(client) == _vids(range(8)), "updates sent after the second host's write ended"
    assert _seen_lines_one(caplog, seen.WRITER) == [
        seen._line(seen.WRITER, "apply", reobserved=6, updated=3, failed=3),
        seen._line(seen.WRITER, "apply", reobserved=5, failed=2, lost=3)]
    assert [client.row(i, seen.SHOP_B)["last_seen"] for i in range(8, 11)] == [seen._iso(-1440)] * 3


# ---------------------------------------------------------------------------------------------------------
# CONTROL rows: off, count-only and the operator's route on a store that refuses every update
# ---------------------------------------------------------------------------------------------------------

def test_inc_seenb_c01_writer_off_refusing_store_as_merged(monkeypatch, caplog):
    """Switch absent or at an off word: the first refused update ends the call; no counts line, no WARNING."""
    seen._clean(monkeypatch)
    caplog.set_level(logging.INFO)
    for value in (None, "false"):
        seen._mode(monkeypatch, value)
        caplog.clear()
        raised = []
        client = _writer_client(7, range(7), raised)
        writer = seen._writer(client)
        exc = _catch(lambda w=writer: w.offers(_offers(range(7))))
        assert exc is not None and exc is raised[0] and len(raised) == 1, value
        assert [q.kind() for q in client.executed] == ["upsert", "update"], value
        assert _writer_sent(client) == _vids((0,)), value
        assert _seen_lines_one(caplog, seen.WRITER) == [], value
        assert seen._warnings(caplog, seen.WRITER) == [], value
        assert writer.counts.get("offer_updates", 0) == 0, value


def test_inc_seenb_c02_writer_count_only_refusing_store_as_merged(monkeypatch, caplog):
    """The count-only mode: one read, then the first refused update ends the call; failed 1, lost 6."""
    seen._clean(monkeypatch)
    caplog.set_level(logging.INFO)
    seen._mode(monkeypatch, "true")
    raised = []
    client = _writer_client(7, range(7), raised)
    exc = _catch(lambda: seen._writer(client).offers(_offers(range(7))))
    assert exc is not None and exc is raised[0] and len(raised) == 1
    assert [q.kind() for q in client.executed] == ["upsert", "select", "update"]
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "dry", reobserved=7, failed=1,
                                                               lost=6)]
    assert seen._warnings(caplog, seen.WRITER) == []


def test_inc_seenb_c03_ingest_off_refusing_store_as_merged(monkeypatch, caplog):
    """The ingest job's path as the job calls it (the mode from the module's own helper, catch), switch
    absent or at an off word: the first refused update raises."""
    seen._clean(monkeypatch)
    caplog.set_level(logging.INFO)
    for value in (None, "false"):
        seen._mode(monkeypatch, value)
        caplog.clear()
        raised = []
        client = _ingest_client(7, range(7), raised)
        counts, exc = _ingest_call(client, _offers(range(7)), mode=seen._ingest().offer_seen_mode(),
                                   catch=True)
        assert exc is not None and exc is raised[0] and len(raised) == 1, value
        assert [o["op"] for o in client.ops] == ["upsert", "update"], value
        assert counts == {"offer_updates": 0}, value
        assert _seen_lines_one(caplog, seen.INGEST) == [], value
        assert seen._warnings(caplog, seen.INGEST) == [], value


def test_inc_seenb_c04_ingest_count_only_refusing_store_as_merged(monkeypatch, caplog):
    """The ingest job's path at the count-only mode: one read, the first refused update raises."""
    seen._clean(monkeypatch)
    caplog.set_level(logging.INFO)
    raised = []
    client = _ingest_client(7, range(7), raised)
    counts, exc = _ingest_call(client, _offers(range(7)), mode="dry", catch=True)
    assert exc is not None and exc is raised[0] and len(raised) == 1
    assert [o["op"] for o in client.ops] == ["upsert", "select", "update"]
    assert counts == {"offer_updates": 0}, counts
    assert _seen_lines_one(caplog, seen.INGEST) == [seen._line(seen.INGEST, "dry", reobserved=7, failed=1,
                                                               lost=6)]
    assert seen._warnings(caplog, seen.INGEST) == []


def test_inc_seenb_c05_operator_route_raises_at_first_failure(monkeypatch, caplog):
    """The operator's route under apply (no mode, no catch): its first refused update raises; no WARNING."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _ingest_client(7, range(7), raised)
    counts, exc = _ingest_call(client, _offers(range(7)))
    assert exc is not None and exc is raised[0] and len(raised) == 1
    assert _ingest_sent(client) == _vids((0,))
    assert counts == {"offer_updates": 0}, counts
    assert seen._warnings(caplog, seen.INGEST) == []
    assert _seen_lines_one(caplog, seen.INGEST) == [seen._line(seen.INGEST, "apply", reobserved=7, failed=1,
                                                               lost=6)]


# ---------------------------------------------------------------------------------------------------------
# CONTROL rows: failures spread out never end a call
# ---------------------------------------------------------------------------------------------------------
# Layout A: four refused, then a touched, a stale or an unread answer, four times over (16 failures).
# Layout B: refused and touched rows in turn (6 failures).

SPREAD = {
    "four_then_answer": (20, [i for i in range(20) if i not in (4, 9, 14, 19)], {"stale": (9,), "unread": (14,)},
                         {"updated": 2, "stale": 1, "unread": 1, "failed": 16}),
    "in_turn": (12, list(range(0, 12, 2)), {}, {"updated": 6, "failed": 6}),
}


def test_inc_seenb_c06_writer_spread_failures_never_end(monkeypatch, caplog):
    _apply(monkeypatch, caplog)
    for name, (n, refuse, world, want) in SPREAD.items():
        caplog.clear()
        raised = []
        client = _writer_client(n, refuse, raised, **world)
        writer = seen._writer(client)
        out = []
        exc = _catch(lambda w=writer, o=out, k=n: o.append(w.offers(_offers(range(k)))))
        assert exc is None, (name, "the call ended")
        assert out == [want["updated"]], (name, out)
        assert _writer_sent(client) == _vids(range(n)), (name, "an update was not sent")
        assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=n, **want)], name
        assert len(seen._warnings(caplog, seen.WRITER)) == want["failed"], name
        assert writer.counts.get("offer_failed", 0) == want["failed"], name


def test_inc_seenb_c07_ingest_spread_failures_never_end(monkeypatch, caplog):
    _apply(monkeypatch, caplog)
    for name, (n, refuse, world, want) in SPREAD.items():
        caplog.clear()
        raised = []
        client = _ingest_client(n, refuse, raised, **world)
        counts, exc = _ingest_call(client, _offers(range(n)), mode="apply", catch=True)
        assert exc is None, (name, "the call ended")
        assert counts == {"offer_updates": want["updated"]}, (name, counts)
        assert _ingest_sent(client) == _vids(range(n)), (name, "an update was not sent")
        assert _seen_lines_one(caplog, seen.INGEST) == [seen._line(seen.INGEST, "apply", reobserved=n, **want)], name
        assert len(seen._warnings(caplog, seen.INGEST)) == want["failed"], name


def test_inc_seenb_c08_merged_rows_unchanged():
    """The merged rows of tests/test_inc_seen_offer_writer.py stand as merged (CR LF folded to LF)."""
    data = (seen.ROOT / "tests" / "test_inc_seen_offer_writer.py").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest()[:16] == MERGED_ROWS_SHA16, "the merged rows changed"


def _node_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _setting_reads(tree):
    """Calls of getenv, calls of get on environ, subscripts of environ and calls of a mode helper."""
    n = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr == "getenv":
                n += 1
            elif isinstance(f, ast.Attribute) and f.attr == "get" and _node_name(f.value) == "environ":
                n += 1
            elif _node_name(f) in MODE_HELPERS:
                n += 1
        elif isinstance(node, ast.Subscript) and _node_name(node.value) == "environ":
            n += 1
    return n


def test_inc_seenb_c09_no_new_setting_read():
    """The change adds no setting read: per code file, the reads of the environment and the calls of the
    mode helpers stand as before it."""
    got = {rel: _setting_reads(ast.parse((seen.ROOT / rel).read_text(encoding="utf-8")))
           for rel in BOUND_FILES}
    assert got == SETTING_READS, ("setting reads per code file", got)


def test_inc_seenb_c10_writer_count_untouched_at_off_and_count_only(monkeypatch, caplog):
    """Switch absent, at an off word and at the count-only mode: over many refusing calls the writer's own
    state (all but its counts) stays as built, so its failure count is never touched; switched to apply
    afterwards, the same writer's four failures in a row end nothing."""
    seen._clean(monkeypatch)
    caplog.set_level(logging.INFO)
    for value in (None, "false", "true"):
        seen._mode(monkeypatch, value)
        raised = []
        client = _writer_client(10, range(10), raised)
        writer = seen._writer(client)
        built = {k: v for k, v in vars(writer).items() if k != "counts"}
        for i in range(6):
            exc = _catch(lambda w=writer, k=i: w.offers(_offers((k,))))
            assert exc is not None and exc is raised[-1], (value, i, "the refused update did not end the call")
        assert {k: v for k, v in vars(writer).items() if k != "counts"} == built, (value, "the writer moved")
        writer.seen_mode = "apply"
        out = []
        exc = _catch(lambda w=writer, o=out: o.append(w.offers(_offers(range(6, 10)))))
        assert exc is None and out == [0], (value, "four failures under apply ended the call")


def test_inc_seenb_r23_writer_build_fault_after_the_bound_counts_once(monkeypatch, caplog):
    """After a call ended at the bound, a call whose first update fails while it is being built (outside the
    per-row catch) is counted as that call's one failure: its line reads failed 1 and lost the rest."""
    _apply(monkeypatch, caplog)
    raised, state = [], {"build": False}
    client = seen.SeenClient(_stored_rows(7), fail=_writer_refuser(range(7), raised),
                             build_fail=lambda name, a: state["build"] and name == "update")
    writer = seen._writer(client)
    exc = _catch(lambda: writer.offers(_offers(range(7))))
    assert exc is not None and len(raised) == RUN and exc is raised[RUN - 1], "the first call did not end at the bound"
    caplog.clear()
    state["build"] = True
    exc = _catch(lambda: writer.offers(_offers(range(7))))
    assert exc is not None and exc not in raised, "the build's own error did not reach the caller"
    assert _seen_lines_one(caplog, seen.WRITER) == [seen._line(seen.WRITER, "apply", reobserved=7, failed=1,
                                                               lost=7)]


def test_inc_seenb_c11_ingest_count_is_one_calls_own(monkeypatch, caplog):
    """The ingest path's count is one call's own: two calls in a row with four refused updates each end
    neither call."""
    _apply(monkeypatch, caplog)
    raised = []
    client = _ingest_client(4, range(4), raised)
    for turn in (1, 2):
        counts, exc = _ingest_call(client, _offers(range(4)), mode="apply", catch=True)
        assert exc is None, (turn, "the call ended")
        assert counts == {"offer_updates": 0}, (turn, counts)
    assert len(raised) == 8, "an update of the second call was not sent"
