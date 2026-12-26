"""The baseline for the rules: four simple checks, the earliest hit wins.

This is what the console used first. Each check returns at most one finding, the
first place it fires.

1. ``first_error``: the first step whose status or kind is error.
2. ``retry_loop``: the same tool called with identical arguments, with no other
   tool call in between, three or more times, or twice when the first result was
   an error. Points at the first call of the loop.
3. ``ignored_result``: a tool result that is an error, followed by a model output
   that shares none of its distinctive words and acknowledges no problem. Points
   at the result.
4. ``task_drift``: two consecutive model outputs, each with at least five
   distinctive words, that share none with the task, after at least one that did.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

from review_console.model import Run, Step, text_of
from review_console.words import ACK_WORDS, distinctive_words, is_error_result

HEURISTICS = ("first_error", "retry_loop", "ignored_result", "task_drift")


@dataclass
class Finding:
    heuristic: str
    step_index: int
    reason: str
    end_index: int | None = None
    related: list[int] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _signature(step: Step) -> str:
    return step.name + "\x00" + json.dumps(step.input, sort_keys=True, default=str)


def first_error(run: Run) -> Finding | None:
    for s in run.steps:
        if s.kind == "error" or s.status == "error":
            what = s.error or text_of(s.output)[:200] or "status error"
            return Finding("first_error", s.index, f"{s.kind} `{s.name}` failed: {what[:200]}")
    return None


def retry_loop(run: Run) -> Finding | None:
    calls = [s for s in run.steps if s.kind == "tool_call"]
    results_by_call = _results_by_call(run)
    i = 0
    while i < len(calls):
        sig = _signature(calls[i])
        j = i
        while j + 1 < len(calls) and _signature(calls[j + 1]) == sig:
            j += 1
        count = j - i + 1
        first_result = results_by_call.get(calls[i].index)
        first_failed = first_result is not None and is_error_result(first_result)
        if count >= 3 or (count >= 2 and first_failed):
            idxs = [c.index for c in calls[i : j + 1]]
            why = "after an error result" if first_failed else "with identical arguments"
            return Finding(
                "retry_loop",
                calls[i].index,
                f"`{calls[i].name}` called {count} times in a row {why} "
                f"(steps {', '.join(map(str, idxs))})",
                end_index=calls[j].index,
                related=idxs,
            )
        i = j + 1
    return None


def _results_by_call(run: Run) -> dict[int, Step]:
    """Map each tool_call index to the tool_result that answers it (by id, else by name)."""
    out: dict[int, Step] = {}
    pending: list[Step] = []
    for s in run.steps:
        if s.kind == "tool_call":
            pending.append(s)
        elif s.kind == "tool_result" and pending:
            cid = s.attributes.get("tool_call_id")
            match = None
            if cid:
                match = next((p for p in pending if p.attributes.get("tool_call_id") == cid), None)
            if match is None:
                match = next((p for p in pending if p.name == s.name), pending[0])
            pending.remove(match)
            out[match.index] = s
    return out


def ignored_result(run: Run) -> Finding | None:
    steps = run.steps
    for i, s in enumerate(steps):
        if s.kind != "tool_result" or not is_error_result(s):
            continue
        nxt = None
        for t in steps[i + 1 :]:
            if t.kind == "model_call":
                nxt = t
                break
            if t.kind == "tool_result":
                break
        if nxt is None or nxt.output is None:
            continue
        out_text = text_of(nxt.output).lower()
        if any(a in out_text for a in ACK_WORDS):
            continue
        result_words = distinctive_words(s.error or s.output)
        if not result_words:
            continue
        if result_words & distinctive_words(nxt.output):
            continue
        return Finding(
            "ignored_result",
            s.index,
            f"`{s.name}` returned an error at step {s.index} and the model output at step "
            f"{nxt.index} does not mention it",
            related=[nxt.index],
        )
    return None


def task_drift(run: Run, *, min_words: int = 5) -> Finding | None:
    task_words = distinctive_words(run.task)
    if len(task_words) < 3:
        return None
    outputs = [s for s in run.steps if s.kind == "model_call" and s.output is not None]
    seen_on_task = False
    for a, b in zip(outputs, outputs[1:], strict=False):
        wa = distinctive_words(a.output)
        wb = distinctive_words(b.output)
        if wa & task_words:
            seen_on_task = True
            continue
        if not seen_on_task:
            continue
        if len(wa) >= min_words and len(wb) >= min_words and not (wb & task_words):
            sample = ", ".join(sorted(wa - task_words)[:5])
            return Finding(
                "task_drift",
                a.index,
                f"model outputs at steps {a.index} and {b.index} share no words with the task "
                f"(they talk about: {sample})",
                related=[b.index],
            )
    return None


def find_failures(run: Run) -> dict[str, Any]:
    findings = [
        f for f in (first_error(run), retry_loop(run), ignored_result(run), task_drift(run)) if f
    ]
    order = {h: n for n, h in enumerate(HEURISTICS)}
    findings.sort(key=lambda f: (f.step_index, order[f.heuristic]))
    return {
        "findings": [f.to_dict() for f in findings],
        "earliest": findings[0].to_dict() if findings else None,
    }
