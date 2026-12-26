"""Rules that name the step to blame for a failed run.

Each rule returns hits. A hit names the step to blame and the step where the
mistake can be seen, which is often a later one: a tool call fails because of
what the model asked for one step earlier. No rule calls a model.

``find_failures`` keeps the first hit of every rule and scores the steps they
name. A rule's weight is the share of labelled runs in which its first hit was
the step people marked, so the score of a step named by several rules is
1 - (1 - w1)(1 - w2)..., reduced by a tenth for every model call before it,
because the question is where the run went wrong first. The weights come from
``study/rule_accuracy.py --fit`` and are kept in ``rule_weights.json``.
"""

from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

from .model import Run, Step, text_of
from .words import ACK_WORDS, distinctive_words, is_error_result


@dataclass(frozen=True)
class Hit:
    rule: str
    step_index: int
    evidence_index: int
    reason: str
    related: list[int] = field(default_factory=list)


SNAKE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")
CODE = re.compile(r"```[\w]*\n(.*?)(?:```|\Z)", re.S)
DONE = re.compile(r"final_answer\s*\(|\bFINAL ANSWER\b|\bTERMINATE\b|name final_answer")


class Trace:
    """A run with the lookups the rules share, each worked out once."""

    def __init__(self, run: Run) -> None:
        self.run = run
        self.steps = run.steps

    @cached_property
    def outputs(self) -> list[str]:
        return [text_of(s.output) for s in self.steps]

    @cached_property
    def models(self) -> list[Step]:
        return [s for s in self.steps if s.kind == "model_call"]

    @cached_property
    def tools(self) -> dict[str, list[str] | None]:
        """Tools the run declared or used. The value is None when parameters are unknown."""
        known: dict[str, list[str] | None] = {}
        for s in self.steps:
            if s.kind == "tool_call":
                known[s.name] = None
        known.update(self.run.metadata.get("tools") or {})
        return known

    @cached_property
    def agents_and_tools(self) -> frozenset[str]:
        """Names the model can call. Managed agents are only declared in the prompt."""
        names = set(self.tools)
        for s in self.models[:3]:
            names.update(re.findall(r"(?:^|\n)\s*-?\s*([a-z]+(?:_[a-z]+)+): ", text_of(s.input)))
        return frozenset(names)

    @cached_property
    def _model_by_parent(self) -> dict[str, list[int]]:
        out: dict[str, list[int]] = {}
        for s in self.models:
            if s.attributes.get("parent_id"):
                out.setdefault(s.attributes["parent_id"], []).append(s.index)
        return out

    @cached_property
    def _model_before(self) -> list[int | None]:
        out: list[int | None] = []
        last = None
        for s in self.steps:
            out.append(last)
            if s.kind == "model_call":
                last = s.index
        return out

    def author(self, step: Step) -> int:
        """The model call that led to a step: its own when it is one.

        With spans, a nested agent may have run in between, so the parent decides.
        Without them it is the model call before.
        """
        if step.kind == "model_call":
            return step.index
        for key in ("span_id", "parent_id"):
            siblings = self._model_by_parent.get(step.attributes.get(key) or "", [])
            near = bisect_right(siblings, step.index)
            if near:
                return siblings[0] if key == "span_id" else siblings[near - 1]
        before = self._model_before[step.index]
        return step.index if before is None else before

    @cached_property
    def spoken(self) -> list[Step]:
        """Model calls without a planner's private notes or a page read aloud."""
        return [
            s
            for s in self.models
            if "thought" not in s.name
            and "Viewport" not in self.outputs[s.index][:4000]
            and "The viewport shows" not in self.outputs[s.index][:4000]
        ]


def failed_action(t: Trace) -> Iterator[Hit]:
    """A step failed. Blame the model call that asked for it."""
    for s in t.steps:
        if s.status == "error" or s.kind == "error":
            what = (s.error or t.outputs[s.index] or "failed").strip().splitlines()[-1:]
            yield Hit("failed_action", t.author(s), s.index, f"`{s.name}` failed: {what[0][:160]}")


def named_not_called(t: Trace) -> Iterator[Hit]:
    """The text says it uses a tool, the code or the calls do not."""
    for s in t.models:
        text = t.outputs[s.index]
        code = "\n".join(CODE.findall(text))
        if not code:
            continue
        said = CODE.sub(" ", text)
        named = {w for w in SNAKE.findall(said)} & t.agents_and_tools
        named -= {"final_answer"}
        missing = sorted(n for n in named if not re.search(rf"\b{re.escape(n)}\s*\(", code))
        if named and len(missing) == len(named):
            yield Hit(
                "named_not_called",
                s.index,
                s.index,
                f"says it uses `{missing[0]}` but the code never calls it",
            )


def never_used_tools(t: Trace) -> Iterator[Hit]:
    """The run ends and no tool was ever used. Blame the first call that acts on the task.

    Only runs that could have used one count: they were given tools besides
    ``final_answer``, or they are a chat in which nobody ran code or opened a page.
    """
    chat = t.run.source_format == "agent_chat"
    if not chat and not t.agents_and_tools - {"final_answer"}:
        return
    if len(t.spoken) < len(t.models) and chat:
        return
    for s in t.steps:
        if s.kind == "tool_call" and s.name != "final_answer":
            return
        if chat and s.kind == "tool_result" and "exitcode" in t.outputs[s.index][:40]:
            return
    acting = t.models[1:] if chat else [s for s in t.models if "```" in t.outputs[s.index]]
    if acting:
        at = acting[0].index
        yield Hit(
            "never_used_tools", at, at, "acts on the task, and no tool is used in the whole run"
        )


def undeclared_argument(t: Trace) -> Iterator[Hit]:
    for s in t.steps:
        if s.kind != "tool_call" or not isinstance(s.input, dict):
            continue
        known = t.tools.get(s.name)
        extra = [
            k for k in s.input if k == "" or (known is not None and k not in known and k != "args")
        ]
        if extra:
            yield Hit(
                "undeclared_argument",
                t.author(s),
                s.index,
                f"`{s.name}` does not take an argument named {extra[0]!r}",
            )


INVENTED = re.compile(
    r"\b(?:simulat(?:e|ed|ing)|hypothetical|placeholders?|mock(?:ed)? (?:data|up)|dummy|"
    r"example (?:data|values?)|sample data(?:set)?|for (?:demonstration|illustration)|"
    r"let(?:'|’)?s assume|(?:i|we)(?: will|'ll|’ll)? assume|assum(?:e|ing) (?:that |the )|"
    r"based on (?:my|general|common|prior) knowledge|from memory|"
    r"typical(?:ly)? (?:values?|price|cost))",
    re.I,
)


def invented_data(t: Trace) -> Iterator[Hit]:
    for s in t.spoken:
        m = INVENTED.search(t.outputs[s.index])
        if m:
            yield Hit("invented_data", s.index, s.index, f"works with made-up values (“{m[0]}”)")


COMPLAINT = re.compile(
    r"\b(?:did(?: not|n't|n’t) (?:yield|return|provide|produce|find|contain|give|work|include)|"
    r"(?:was|were|is|are)(?: not|n't|n’t) (?:able|successful|found|available|defined)|unable to|"
    r"unsuccessful|(?:no|without) (?:relevant|useful|specific|direct) |incorrect(?:ly)?|"
    r"it (?:seems|appears|looks like) (?:that )?(?:there|the|we)|apologi[sz]e|encountered an? |"
    r"error (?:occurred|indicates|was)|failed to)",
    re.I,
)


def next_speaker_complains(t: Trace) -> Iterator[Hit]:
    """The next model call says that what it was given did not work."""
    for a, b in zip(t.spoken, t.spoken[1:], strict=False):
        m = COMPLAINT.search(t.outputs[b.index][:700])
        if m:
            yield Hit(
                "next_speaker_complains",
                a.index,
                b.index,
                f"the next model call says “{m[0].strip()}”",
            )


EMPTY = re.compile(
    r"(?:\s*(?:None|null|\[\s*\]|\{\s*\}|nan|0|no (?:results?|matches|output)[^\n]{0,60})\s*)\Z|"
    r"\s*(?:Execution logs:\s*)(?:Last output from code snippet:\s*)?"
    r"(?:None|\[\s*\]|\{\s*\})?\s*\Z|"
    r"\s*exitcode: 0 \(execution succeeded\)\s*Code output:\s*(?:None|\[\s*\]|\{\s*\})?\s*\Z",
    re.I,
)


def empty_result(t: Trace) -> Iterator[Hit]:
    for s in t.steps:
        if s.kind == "tool_result" and s.status == "ok" and s.name != "final_answer":
            if EMPTY.match(t.outputs[s.index]):
                yield Hit("empty_result", t.author(s), s.index, f"`{s.name}` came back empty")


def _words(value: Any) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9_]{3,}", json.dumps(value, default=str).lower()))


def retry_loop(t: Trace) -> Iterator[Hit]:
    """The same call three times in a row, or twice when the first one failed.

    Arguments may differ a little, so a loop that only changes a page number or a
    word of a query still counts. Any other call in between ends the loop.
    """
    calls = [(s, _words(s.input)) for s in t.steps if s.kind == "tool_call"]

    def same(a: tuple[Step, frozenset[str]], b: tuple[Step, frozenset[str]]) -> bool:
        (x, xw), (y, yw) = a, b
        if x.name != y.name:
            return False
        return x.input == y.input or (len(xw) >= 3 and len(xw & yw) / len(xw | yw) >= 0.8)

    first = 0
    for n in range(1, len(calls) + 1):
        if n < len(calls) and same(calls[n - 1], calls[n]):
            continue
        loop = [s for s, _ in calls[first:n]]
        first = n
        after = t.steps[loop[0].index + 1 : loop[0].index + 2] if loop else []
        failed = any(s.kind == "tool_result" and is_error_result(s) for s in after)
        if len(loop) >= 3 or (len(loop) == 2 and failed):
            yield Hit(
                "retry_loop",
                t.author(loop[1]),
                loop[0].index,
                f"`{loop[0].name}` called {len(loop)} times in a row with the same or nearly "
                f"the same arguments",
                [s.index for s in loop[1:]],
            )


def ignored_result(t: Trace) -> Iterator[Hit]:
    """A tool failed and the next model output carries on as if it had not."""
    for i, s in enumerate(t.steps[:-1]):
        nxt = t.steps[i + 1]
        if s.kind != "tool_result" or nxt.kind != "model_call" or nxt.output is None:
            continue
        if not is_error_result(s):
            continue
        said = t.outputs[nxt.index].lower()
        words = distinctive_words(s.error or s.output)
        if words and not any(a in said for a in ACK_WORDS) and not words & distinctive_words(said):
            yield Hit(
                "ignored_result",
                nxt.index,
                s.index,
                f"`{s.name}` returned an error at step {s.index} and the next output "
                "does not mention it",
            )


def task_drift(t: Trace) -> Iterator[Hit]:
    """Two outputs in a row share no distinctive word with the task, after one that did."""
    task = distinctive_words(t.run.task)
    if len(task) < 3:
        return
    on_task = False
    before: tuple[Step, set[str]] | None = None
    for s in t.models:
        if s.output is None:
            continue
        words = distinctive_words(t.outputs[s.index])
        if words & task:
            on_task, before = True, None
        elif on_task and len(words) >= 5:
            if before is not None:
                a, about = before
                yield Hit(
                    "task_drift",
                    a.index,
                    a.index,
                    f"outputs at steps {a.index} and {s.index} share no words with the task "
                    f"(they talk about: {', '.join(sorted(about)[:5])})",
                    [s.index],
                )
            before = (s, words)
        else:
            before = None


def off_target_page(t: Trace) -> Iterator[Hit]:
    """What came back shares almost no words with the instruction it answers."""
    asked: Step | None = None
    for s in t.models:
        if "->" in s.name:
            asked = s
        elif asked is not None and s.name in asked.name:
            want = {w for w in _words(t.outputs[asked.index]) if len(w) > 4}
            got = _words(t.outputs[s.index])
            if len(want) >= 4 and len(want & got) / len(want) < 0.4:
                yield Hit(
                    "off_target_page",
                    s.index,
                    asked.index,
                    "shares few words with the instruction it answers",
                )
            asked = None


RULES: dict[str, Callable[[Trace], Iterator[Hit]]] = {
    f.__name__: f
    for f in (
        failed_action,
        named_not_called,
        never_used_tools,
        undeclared_argument,
        invented_data,
        next_speaker_complains,
        empty_result,
        off_target_page,
        retry_loop,
        ignored_result,
        task_drift,
    )
}

WEIGHTS: dict[str, float] = json.loads(
    Path(__file__).with_name("rule_weights.json").read_text(encoding="utf-8")
)["weights"]
LATER = 0.9
# Changes when the rules, their words or their weights do. Stored findings carry it.
FINGERPRINT = hashlib.sha256(
    b"".join(
        Path(__file__).with_name(n).read_bytes().replace(b"\r\n", b"\n")
        for n in ("rules.py", "words.py", "rule_weights.json")
    )
).hexdigest()[:16]


def first_hits(run: Run) -> tuple[Trace, dict[str, Hit]]:
    trace = Trace(run)
    hits = ((name, next(rule(trace), None)) for name, rule in RULES.items())
    return trace, {name: hit for name, hit in hits if hit}


def rank(trace: Trace, hits: dict[str, Hit], weights: dict[str, float]) -> list[tuple[int, float]]:
    """Steps named by the hits with their scores, best first. The earlier step wins a tie."""
    miss: dict[int, float] = {}
    for name, hit in hits.items():
        miss[hit.step_index] = miss.get(hit.step_index, 1.0) * (1 - weights[name])
    models = [s.index for s in trace.models]
    scored = [
        (step, (1 - m) * LATER ** max(0, bisect_right(models, step) - 1))
        for step, m in miss.items()
    ]
    return sorted(scored, key=lambda x: (-x[1], x[0]))


def find_failures(run: Run) -> dict[str, Any]:
    """Findings, most likely cause first, and the one to jump to."""
    trace, hits = first_hits(run)
    order = {step: n for n, (step, _) in enumerate(rank(trace, hits, WEIGHTS))}
    found = sorted(hits.values(), key=lambda h: (order[h.step_index], -WEIGHTS[h.rule]))
    findings = [{**asdict(h), "weight": WEIGHTS[h.rule]} for h in found]
    return {"findings": findings, "jump": findings[0] if findings else None}
