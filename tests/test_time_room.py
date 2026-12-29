"""TIME-ROOM: what stands after the collection and after every tenth test file is set
aside (tests/conftest.py), so that a full garbage pass stops no timed row."""

import gc
import itertools
from types import SimpleNamespace

import pytest

from tests import conftest


def test_the_collected_suite_is_set_aside():
    assert gc.get_freeze_count() > 10_000


def test_garbage_goes_before_the_rest_is_set_aside(monkeypatch):
    """What is set aside with the rest would never be given back."""
    done = []
    monkeypatch.setattr(conftest.gc, "collect", lambda: done.append("collect"))
    monkeypatch.setattr(conftest.gc, "freeze", lambda: done.append("freeze"))
    conftest._set_aside_what_stands()
    assert done == ["collect", "freeze"]


@pytest.mark.parametrize(
    "following, files, times",
    [
        ("tests/test_a.py", 10, 0),
        ("tests/test_b.py", 9, 0),
        ("tests/test_b.py", 10, 1),
        (None, 10, 0),
    ],
    ids=["same file", "ninth file", "tenth file", "the end"],
)
def test_what_ten_files_leave_is_set_aside_before_the_next_one(
    monkeypatch, following, files, times
):
    calls = []
    monkeypatch.setattr(conftest, "_FILES_RUN", itertools.count(files))
    monkeypatch.setattr(conftest, "_set_aside_what_stands", lambda: calls.append(1))
    here = SimpleNamespace(path="tests/test_a.py")
    step = conftest.pytest_runtest_protocol(
        here, following and SimpleNamespace(path=following)
    )
    next(step)
    assert calls == []
    with pytest.raises(StopIteration) as end:
        step.send("the result")
    assert end.value.value == "the result"
    assert len(calls) == times
