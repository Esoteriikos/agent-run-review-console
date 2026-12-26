"""Align two runs step by step so they can be shown side by side.

Steps are reduced to a signature (kind and name) and aligned with
``difflib.SequenceMatcher``. Equal signatures pair up; replaced stretches pair
positionally and spill the remainder to one side; inserted and deleted
stretches are one-sided. Paired steps are marked ``same`` when status, output
and (for tool calls) input agree and ``changed`` otherwise. Model inputs are
left out: they carry the whole conversation, so one early difference would mark
every later model call as changed.
"""

from __future__ import annotations

import json
from difflib import SequenceMatcher
from typing import Any

from .model import Run, Step


def _sig(s: Step) -> str:
    return f"{s.kind}:{s.name}"


def _same_payload(a: Step, b: Step) -> bool:
    if a.status != b.status:
        return False
    if a.kind == "tool_call" and json.dumps(a.input, sort_keys=True, default=str) != json.dumps(
        b.input, sort_keys=True, default=str
    ):
        return False
    return json.dumps(a.output, sort_keys=True, default=str) == json.dumps(
        b.output, sort_keys=True, default=str
    )


def align(a: Run, b: Run) -> dict[str, Any]:
    sa = [_sig(s) for s in a.steps]
    sb = [_sig(s) for s in b.steps]
    sm = SequenceMatcher(None, sa, sb, autojunk=False)
    pairs: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2), strict=True):
                match = "same" if _same_payload(a.steps[i], b.steps[j]) else "changed"
                pairs.append({"a": i, "b": j, "match": match})
        elif tag == "replace":
            n = min(i2 - i1, j2 - j1)
            for k in range(n):
                pairs.append({"a": i1 + k, "b": j1 + k, "match": "changed"})
            for i in range(i1 + n, i2):
                pairs.append({"a": i, "b": None, "match": "only_a"})
            for j in range(j1 + n, j2):
                pairs.append({"a": None, "b": j, "match": "only_b"})
        elif tag == "delete":
            for i in range(i1, i2):
                pairs.append({"a": i, "b": None, "match": "only_a"})
        elif tag == "insert":
            for j in range(j1, j2):
                pairs.append({"a": None, "b": j, "match": "only_b"})
    counts = {
        k: sum(1 for p in pairs if p["match"] == k) for k in ("same", "changed", "only_a", "only_b")
    }
    first_diff = next((n for n, p in enumerate(pairs) if p["match"] != "same"), None)
    return {
        "a": a.summary(),
        "b": b.summary(),
        "pairs": pairs,
        "counts": counts,
        "first_difference": first_diff,
        "similarity": round(sm.ratio(), 3),
    }
