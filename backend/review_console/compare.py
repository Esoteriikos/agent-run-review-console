"""Align two runs step by step so they can be shown side by side.

Steps are reduced to a signature (kind and name) and aligned with
``difflib.SequenceMatcher``. Equal signatures pair up; replaced stretches pair
positionally and spill the remainder to one side; inserted and deleted stretches
are one-sided. Paired steps are ``same`` when their digests agree (see
``store.digest``) and ``changed`` otherwise.

The matcher takes time in proportion to the square of the length, because a run
repeats few signatures many times. Runs longer than ``WINDOW`` steps are first
cut at anchors, as in a patience diff: steps whose content occurs exactly once in
each run and in the same order. The matcher then only sees the gaps between
anchors. A gap that is still longer than ``WINDOW`` is aligned one window at a
time: match the next ``WINDOW`` steps of both, keep the first half of the result,
and go on from there.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from collections.abc import Iterator
from difflib import SequenceMatcher
from typing import Any

WINDOW = 1000

Signed = tuple[list[str], list[bytes]]  # signatures and digests, as Store.signatures returns
Opcode = tuple[str, int, int, int, int]


def _opcodes(a: list[str], b: list[str]) -> list[Opcode]:
    return SequenceMatcher(None, a, b, autojunk=False).get_opcodes()


def anchors(a: Signed, b: Signed) -> list[tuple[int, int]]:
    """Steps that occur once in each run, as the longest list that is in order in both."""

    def once(run: Signed) -> dict[tuple[str, bytes], int]:
        keys = list(zip(*run, strict=True))
        counts = Counter(keys)
        return {k: i for i, k in enumerate(keys) if counts[k] == 1}

    in_b = once(b)
    pairs = [(i, in_b[k]) for k, i in once(a).items() if k in in_b]
    # Longest increasing subsequence of the positions in b.
    ends: list[int] = []
    last: list[int] = []
    before: list[int] = []
    for n, (_, j) in enumerate(pairs):
        at = bisect_left(ends, j)
        before.append(last[at - 1] if at else -1)
        ends[at : at + 1] = [j]
        last[at : at + 1] = [n]
    chain = []
    n = last[-1] if last else -1
    while n >= 0:
        chain.append(pairs[n])
        n = before[n]
    return chain[::-1]


def _windowed(a: list[str], b: list[str], window: int) -> Iterator[Opcode]:
    i = j = 0
    while len(a) - i > window or len(b) - j > window:
        half = window // 2
        kept_i, kept_j = i, j
        for tag, i1, i2, j1, _ in _opcodes(a[i : i + window], b[j : j + window]):
            if tag != "equal":
                continue
            if (i + i1, j + j1) != (kept_i, kept_j):
                yield "replace", kept_i, i + i1, kept_j, j + j1
            size = min(i2 - i1, max(1, half - i1))
            yield "equal", i + i1, i + i1 + size, j + j1, j + j1 + size
            kept_i, kept_j = i + i1 + size, j + j1 + size
            if i1 + size >= half:
                break
        # What does not match at the end of a window may match in the next one.
        if (kept_i, kept_j) == (i, j):  # nothing in common in the whole window
            kept_i, kept_j = min(len(a), i + window), min(len(b), j + window)
            yield "replace", i, kept_i, j, kept_j
        i, j = kept_i, kept_j
    for tag, i1, i2, j1, j2 in _opcodes(a[i:], b[j:]):
        yield tag, i + i1, i + i2, j + j1, j + j2


def opcodes(a: Signed, b: Signed, window: int = WINDOW) -> Iterator[Opcode]:
    """Like ``SequenceMatcher.get_opcodes`` on the signatures, in pieces for long runs."""
    (sa, _), (sb, _) = a, b
    if len(sa) <= window and len(sb) <= window:
        yield from _opcodes(sa, sb)
        return
    i = j = 0
    for x, y in [*anchors(a, b), (len(sa), len(sb))]:
        for tag, i1, i2, j1, j2 in _windowed(sa[i:x], sb[j:y], window):
            yield tag, i + i1, i + i2, j + j1, j + j2
        if x < len(sa):
            yield "equal", x, x + 1, y, y + 1
        i, j = x + 1, y + 1


def align(a: Signed, b: Signed, window: int = WINDOW) -> dict[str, Any]:
    (sa, da), (sb, db) = a, b
    pairs: list[dict[str, Any]] = []
    matched = 0
    for tag, i1, i2, j1, j2 in opcodes(a, b, window):
        n = min(i2 - i1, j2 - j1)
        for i, j in zip(range(i1, i1 + n), range(j1, j1 + n), strict=True):
            same = tag == "equal" and da[i] == db[j]
            pairs.append({"a": i, "b": j, "match": "same" if same else "changed"})
        pairs += [{"a": i, "b": None, "match": "only_a"} for i in range(i1 + n, i2)]
        pairs += [{"a": None, "b": j, "match": "only_b"} for j in range(j1 + n, j2)]
        matched += n if tag == "equal" else 0
    counts = Counter(p["match"] for p in pairs)
    total = len(sa) + len(sb)
    return {
        "pairs": pairs,
        "counts": {k: counts[k] for k in ("same", "changed", "only_a", "only_b")},
        "first_difference": next((n for n, p in enumerate(pairs) if p["match"] != "same"), None),
        "similarity": round(2 * matched / total, 3) if total else 1.0,
    }
