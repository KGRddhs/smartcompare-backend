"""A robots match-length function whose work is bounded by the lengths of its inputs.

``_match_len_linear(pattern, path)`` gives the same answer as the existing robots
match-length function, ``_match_len``, for every rule and path given as text:
``len(pattern)`` when the rule matches the path from its start, else ``-1``. A star
stands for any run of characters without a line break, a final ``$`` is the end mark
(it also matches before one final line break), and every other character is compared
as written. It takes a number of steps bounded by a constant times
``len(pattern) + len(path)``: one left-to-right scan per rule piece. A pattern or a
path that is not text raises TypeError.
"""

from __future__ import annotations

from typing import List, Tuple


def _piece_table(piece: str) -> Tuple[List[int], int]:
    """The failure table of ``piece`` for ``_find_piece``, and the steps it took."""
    fail = [0] * len(piece)
    k = steps = 0
    for i in range(1, len(piece)):
        while k and piece[i] != piece[k]:
            k = fail[k - 1]
            steps += 1
        steps += 1
        if piece[i] == piece[k]:
            k += 1
        fail[i] = k
    return fail, steps


def _find_piece(piece: str, path: str, pos: int, last_start: int) -> Tuple[int, int]:
    """The earliest start ``s`` with ``pos <= s <= last_start`` where ``piece`` stands in ``path``
    (``-1`` when none), and the steps it took. The text pointer never moves back."""
    m = len(piece)
    if m == 0:
        return pos, 0
    fail, steps = _piece_table(piece)
    q = 0
    for j in range(pos, min(len(path), last_start + m)):
        ch = path[j]
        while q and ch != piece[q]:
            q = fail[q - 1]
            steps += 1
        steps += 1
        if ch == piece[q]:
            q += 1
            if q == m:
                return j - m + 1, steps
    return -1, steps


def _match_len_linear_counted(pattern: str, path: str) -> Tuple[int, int]:
    """``_match_len_linear``'s answer and the steps it took (the step count is for tests).
    A pattern or a path that is not text raises TypeError; the empty pattern answers -1.
    """
    if not isinstance(pattern, str) or not isinstance(path, str):
        raise TypeError("pattern and path must be str")
    if not pattern:
        return -1, 0
    end_mark = pattern.endswith("$")
    pieces = (pattern[:-1] if end_mark else pattern).split("*")
    n = len(path)
    first = pieces[0]
    steps = len(first) + 1
    if len(pieces) == 1:
        if end_mark:
            hit = path == first or path == first + "\n"
        else:
            hit = path.startswith(first)
        return (len(pattern) if hit else -1), steps
    if not path.startswith(first):
        return -1, steps
    pos = len(first)
    nl = -1
    for idx in range(1, len(pieces)):
        piece = pieces[idx]
        if nl < pos:
            found = path.find("\n", pos)
            nl = n if found < 0 else found
            steps += nl - pos + 1
        if idx == len(pieces) - 1 and end_mark:
            ends = [n]
            if n and path[n - 1] == "\n":
                ends.append(n - 1)
            for end in ends:
                start = end - len(piece)
                steps += len(piece) + 1
                if pos <= start <= nl and path[start:end] == piece:
                    return len(pattern), steps
            return -1, steps
        start, used = _find_piece(piece, path, pos, nl)
        steps += used
        if start < 0:
            return -1, steps
        pos = start + len(piece)
    return len(pattern), steps


def _match_len_linear(pattern: str, path: str) -> int:
    """``_match_len``'s answer for every str ``pattern`` and ``path``, in a number of steps
    bounded by a constant times ``len(pattern) + len(path)``. A final ``$`` is the end mark
    (it also matches before one final line break), a ``$`` elsewhere is a literal, the star
    does not cross a line break, and the answer is ``len(pattern)`` on a match, else -1.
    """
    return _match_len_linear_counted(pattern, path)[0]
