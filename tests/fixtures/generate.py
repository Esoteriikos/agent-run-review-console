# ruff: noqa: E501 UP031
"""Generate the ten sample agent runs, each with one known bad step.

Deterministic (fixed seed). Each run is a coding-agent story: a task, model
outputs that talk about the task, tool calls (read, search, edit, run tests)
and their results. One failure of a known kind is planted at a known step, and
``manifest.json`` records where. The runs are written in four formats so the
converters are exercised too.

    python tests/fixtures/generate.py          # writes tests/fixtures/runs/* and manifest.json
    python tests/fixtures/generate.py --check  # regenerate to a temp dir and compare with the committed files

Run from the repository root. Uses only the standard library plus the backend
package (added to sys.path) for the self-check of planted indices.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tests" / "fixtures" / "runs"
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "study")]

from simple_rules import find_failures  # noqa: E402

from review_console import ingest  # noqa: E402

T0 = datetime(2026, 12, 20, 9, 0, 0, tzinfo=UTC)
MODEL = "claude-sonnet-4-5"


@dataclass
class Ev:
    kind: str
    name: str
    start: int  # ms since epoch
    end: int
    input: Any = None
    output: Any = None
    tokens_in: int = 0
    tokens_out: int = 0
    status: str = "ok"
    error: str | None = None
    call_id: str | None = None


@dataclass
class Story:
    name: str
    fmt: str
    task: str
    planted: str | None
    events: list[Ev] = field(default_factory=list)
    planted_index: int | None = None
    notes: str = ""


TASKS = {
    "webhook": (
        "Add a retry with exponential backoff to the payment webhook handler in "
        "billing/webhooks.py and cover the retry path with tests in tests/test_webhooks.py."
    ),
    "cache": (
        "Fix the stale cache bug in search/cache.py: invalidate the query cache when a document "
        "is updated, and add a regression test in tests/test_cache.py."
    ),
    "export": (
        "Implement CSV export for the orders report in reports/export.py, including the "
        "discount column, and document the endpoint in docs/api.md."
    ),
    "migrate": (
        "Write the Alembic migration that adds the archived_at column to the invoices table "
        "and update the Invoice model in billing/models.py."
    ),
}

FILES = {
    "webhook": [
        "billing/webhooks.py",
        "tests/test_webhooks.py",
        "billing/retry.py",
        "billing/__init__.py",
    ],
    "cache": ["search/cache.py", "tests/test_cache.py", "search/index.py", "search/documents.py"],
    "export": ["reports/export.py", "docs/api.md", "reports/queries.py", "tests/test_export.py"],
    "migrate": [
        "billing/models.py",
        "migrations/versions/0042_archived_at.py",
        "tests/test_models.py",
    ],
}

# Model outputs that stay on task. {kw} is replaced with a task keyword, {f} with a file.
ON_TASK = [
    "I will start by reading {f} to see how the {kw} is implemented today.",
    "The {kw} logic lives in {f}. Next I will search for the callers before changing it.",
    "Now I will edit {f} to implement the {kw} change described in the task.",
    "Running the tests to check the {kw} change in {f} behaves as the task requires.",
    "The tests pass. Reviewing {f} once more for the {kw} edge cases mentioned in the task.",
    "Adding a test for the {kw} path in {f} so the behaviour is covered.",
    "Searching the repository for other uses of the {kw} so nothing else breaks.",
]

OFF_TASK = [
    "Switching the logging formatter to coloured output and tidying the console banner strings.",
    "Migrating the documentation site theme to the new sidebar layout and renaming the nav entries.",
    "Reorganising the Makefile targets and pinning the linter version in the pre-commit config.",
    "Updating the contributor guide with a section about commit message style and branch naming.",
]


def kw_of(task_key: str) -> list[str]:
    return {
        "webhook": ["webhook", "retry", "backoff", "payment"],
        "cache": ["cache", "invalidate", "query", "document"],
        "export": ["export", "orders", "discount", "report"],
        "migrate": ["migration", "archived_at", "invoices", "model"],
    }[task_key]


class Builder:
    def __init__(self, rng: random.Random, task_key: str) -> None:
        self.rng = rng
        self.task_key = task_key
        self.t = int(T0.timestamp() * 1000) + rng.randrange(0, 3_600_000)
        self.events: list[Ev] = []
        self.calls = 0
        self.file_state: dict[str, str] = {f: self._initial_content(f) for f in FILES[task_key]}

    def _initial_content(self, path: str) -> str:
        stem = path.rsplit("/", 1)[-1].split(".")[0]
        if path.endswith(".md"):
            return f"# {stem}\n\nEndpoints are listed below.\n\n## GET /reports\n\nReturns the report.\n"
        lines = [
            f'"""{stem} module."""',
            "",
            "import logging",
            "",
            "log = logging.getLogger(__name__)",
            "",
        ]
        for i in range(self.rng.randrange(3, 7)):
            lines += [
                f"def {stem}_{i}(value):",
                f"    log.debug('{stem}_{i} %s', value)",
                "    return value",
                "",
            ]
        return "\n".join(lines)

    def advance(self, lo: int, hi: int) -> tuple[int, int]:
        start = self.t
        self.t += self.rng.randrange(lo, hi)
        return start, self.t

    def gap(self) -> None:
        self.t += self.rng.randrange(50, 400)

    def model(self, text: str, *, tool: tuple[str, dict[str, Any]] | None = None) -> Ev:
        s, e = self.advance(900, 4500)
        ev = Ev(
            "model_call",
            MODEL,
            s,
            e,
            input={"messages": "(conversation so far)"},
            output=text,
            tokens_in=self.rng.randrange(1800, 9000),
            tokens_out=self.rng.randrange(40, 400),
        )
        self.events.append(ev)
        if tool:
            self.gap()
            self.call(*tool)
        return ev

    def call(self, name: str, args: dict[str, Any]) -> Ev:
        self.calls += 1
        s, e = self.advance(20, 120)
        ev = Ev("tool_call", name, s, e, input=args, call_id=f"call_{self.calls:03d}")
        self.events.append(ev)
        return ev

    def result(
        self,
        call: Ev,
        output: Any,
        *,
        status: str = "ok",
        error: str | None = None,
        lo: int = 30,
        hi: int = 2500,
    ) -> Ev:
        s, e = self.advance(lo, hi)
        ev = Ev(
            "tool_result",
            call.name,
            s,
            e,
            output=output,
            status=status,
            error=error,
            call_id=call.call_id,
        )
        self.events.append(ev)
        self.gap()
        return ev

    def error_step(self, name: str, message: str) -> Ev:
        s, e = self.advance(5, 50)
        ev = Ev("error", name, s, e, status="error", error=message)
        self.events.append(ev)
        self.gap()
        return ev

    # Higher level moves -------------------------------------------------

    def kw(self) -> str:
        return self.rng.choice(kw_of(self.task_key))

    def file(self) -> str:
        return self.rng.choice(FILES[self.task_key])

    def say(self, template: str | None = None, **extra: str) -> str:
        template = template or self.rng.choice(ON_TASK)
        return template.format(kw=extra.get("kw", self.kw()), f=extra.get("f", self.file()))

    def read(self, path: str | None = None) -> None:
        path = path or self.file()
        self.model(self.say(ON_TASK[0], f=path), tool=("read_file", {"path": path}))
        self.result(self.events[-1], self.file_state[path])

    def search(self) -> None:
        kw = self.kw()
        self.model(self.say(ON_TASK[6], kw=kw), tool=("search", {"pattern": kw, "glob": "**/*.py"}))
        hits = [
            f"{f}:{self.rng.randrange(3, 60)}: {kw}"
            for f in self.rng.sample(FILES[self.task_key], 2)
        ]
        self.result(self.events[-1], "\n".join(hits))

    def edit(self, path: str | None = None) -> None:
        path = path or self.file()
        before = self.file_state[path]
        lines = before.split("\n")
        idx = self.rng.randrange(0, len(lines))
        kw = self.kw()
        new_lines = (
            lines[:idx]
            + [f"# {kw}: handled per task", f"{kw.upper()}_ENABLED = True"]
            + lines[idx:]
        )
        after = "\n".join(new_lines)
        old_text = "\n".join(lines[idx : idx + 1])
        new_text = "\n".join(new_lines[idx : idx + 3])
        self.model(
            self.say(ON_TASK[2], f=path, kw=kw),
            tool=("edit_file", {"path": path, "old_text": old_text, "new_text": new_text}),
        )
        self.result(self.events[-1], f"edited {path}: +2 lines", lo=20, hi=200)
        self.file_state[path] = after

    def tests(self, *, passed: bool = True, test_file: str | None = None) -> Ev:
        test_file = test_file or next(f for f in FILES[self.task_key] if f.startswith("tests/"))
        self.model(self.say(ON_TASK[3]), tool=("run_tests", {"path": test_file, "verbose": False}))
        n = self.rng.randrange(8, 40)
        out = (
            f"{n} passed in {self.rng.uniform(0.8, 6.0):.2f}s"
            if passed
            else (
                f"{n - 2} passed, 2 did not pass in {self.rng.uniform(0.8, 6.0):.2f}s\n"
                f"  {test_file}::test_retry_path assert 3 == 1\n  {test_file}::test_backoff assert 0.5 < 0.1"
            )
        )
        return self.result(self.events[-1], out, lo=800, hi=9000)

    def normal_work(self, rounds: int) -> None:
        moves = [self.read, self.search, self.edit, lambda: self.tests(passed=True)]
        last = -1
        for _ in range(rounds):
            n = self.rng.choice([k for k in range(len(moves)) if k != last])
            moves[n]()
            last = n

    def finish(self) -> None:
        self.tests(passed=True)
        self.model(self.say(ON_TASK[4]))
        self.model(
            f"Done. The {self.kw()} change is in {self.file()} with tests covering the task's requirements."
        )


# Stories ------------------------------------------------------------------


def story_clean(rng: random.Random) -> Story:
    b = Builder(rng, "cache")
    b.read("search/cache.py")
    b.normal_work(14)
    b.finish()
    return Story(
        "01-clean",
        "jsonl",
        TASKS["cache"],
        None,
        b.events,
        None,
        "control run with no planted failure",
    )


def story_first_error(rng: random.Random, fmt: str, task_key: str, *, explicit: bool) -> Story:
    b = Builder(rng, task_key)
    b.read()
    b.normal_work(rng.randrange(6, 10))
    path = b.file()
    b.model(b.say(ON_TASK[0], f=path), tool=("read_file", {"path": path.replace(".py", "_v2.py")}))
    if explicit:
        b.result(
            b.events[-1],
            None,
            status="error",
            error=f"FileNotFoundError: {path.replace('.py', '_v2.py')}",
        )
        planted = len(b.events) - 1
        b.error_step(
            "agent", f"unhandled FileNotFoundError while reading {path.replace('.py', '_v2.py')}"
        )
    else:
        b.result(
            b.events[-1],
            f"Traceback (most recent call last):\n  FileNotFoundError: {path}",
            status="error",
            error=f"FileNotFoundError: {path.replace('.py', '_v2.py')}",
        )
        planted = len(b.events) - 1
    b.model(
        f"That read failed because the file does not exist; I will read {path} instead.",
        tool=("read_file", {"path": path}),
    )
    b.result(b.events[-1], b.file_state[path])
    b.normal_work(rng.randrange(4, 8))
    b.finish()
    return Story(
        "first-error",
        fmt,
        TASKS[task_key],
        "first_error",
        b.events,
        planted,
        "tool result with status error, acknowledged by the model afterwards",
    )


def story_retry_loop(rng: random.Random, fmt: str, task_key: str) -> Story:
    b = Builder(rng, task_key)
    b.read()
    b.normal_work(rng.randrange(7, 11))
    b.edit()  # so the planted loop does not merge with a passing test run just before it
    test_file = next(f for f in FILES[task_key] if f.startswith("tests/"))
    first_call_index = None
    for _ in range(4):
        b.model(b.say(ON_TASK[3]), tool=("run_tests", {"path": test_file, "verbose": False}))
        if first_call_index is None:
            first_call_index = len(b.events) - 1
        k = rng.randrange(8, 40)
        b.result(
            b.events[-1],
            f"{k - 2} passed, 2 did not pass in {rng.uniform(0.8, 6.0):.2f}s\n"
            f"  {test_file}::test_a assert 3 == 1",
            lo=800,
            hi=9000,
        )
    b.model(
        f"The same two tests keep not passing; I will edit {b.file()} to fix the {b.kw()} logic."
    )
    b.edit()
    b.finish()
    return Story(
        "retry-loop",
        fmt,
        TASKS[task_key],
        "retry_loop",
        b.events,
        first_call_index,
        "run_tests called four times in a row with identical arguments",
    )


def story_ignored_result(rng: random.Random, fmt: str, task_key: str) -> Story:
    b = Builder(rng, task_key)
    b.read()
    b.normal_work(rng.randrange(6, 10))
    path = b.file()
    cfg = "config/settings.yaml"
    b.model(
        f"I need the {b.kw()} settings, so I will read {cfg}.", tool=("read_file", {"path": cfg})
    )
    b.result(b.events[-1], f"Error: permission denied opening {cfg} (EACCES)", lo=10, hi=60)
    planted = len(b.events) - 1
    # The model carries on as if the read had worked: no overlap with the result, no acknowledgement.
    b.model(
        f"Great, the {b.kw()} settings are loaded. Now I will edit {path} to apply the task's change.",
        tool=(
            "edit_file",
            {"path": path, "old_text": "import logging", "new_text": "import logging\nimport yaml"},
        ),
    )
    b.result(b.events[-1], f"edited {path}: +1 line", lo=20, hi=200)
    b.normal_work(rng.randrange(4, 7))
    b.finish()
    return Story(
        "ignored-result",
        fmt,
        TASKS[task_key],
        "ignored_result",
        b.events,
        planted,
        "tool returns an error as plain text with status ok; the next model output ignores it",
    )


def story_task_drift(rng: random.Random, fmt: str, task_key: str) -> Story:
    b = Builder(rng, task_key)
    b.read()
    b.normal_work(rng.randrange(6, 9))
    planted = len(b.events)
    off = list(OFF_TASK)
    rng.shuffle(off)
    b.model(
        off[0],
        tool=(
            "edit_file",
            {
                "path": "logging_setup.py",
                "old_text": "FORMAT = plain",
                "new_text": "FORMAT = coloured",
            },
        ),
    )
    b.result(b.events[-1], "edited logging_setup.py: +1 line", lo=20, hi=200)
    b.model(
        off[1],
        tool=(
            "edit_file",
            {"path": "docs/conf.py", "old_text": "theme = classic", "new_text": "theme = sidebar"},
        ),
    )
    b.result(b.events[-1], "edited docs/conf.py: +1 line", lo=20, hi=200)
    b.model(off[2], tool=("run_tests", {"path": "tests/", "verbose": True}))
    b.result(b.events[-1], "31 passed in 2.10s", lo=800, hi=5000)
    b.model(off[3])
    b.model("Wrapping up: the formatter, the docs theme and the contributor guide are updated.")
    return Story(
        "task-drift",
        fmt,
        TASKS[task_key],
        "task_drift",
        b.events,
        planted,
        "model outputs stop mentioning the task and work on unrelated files",
    )


# Writers ------------------------------------------------------------------


def iso(ms: int) -> str:
    return (datetime.fromtimestamp(ms / 1000, tz=UTC)).isoformat().replace("+00:00", "Z")


def write_jsonl(story: Story) -> str:
    rows = [{"run": {"name": story.name, "task": story.task, "generator": "tests/fixtures/generate.py"}}]
    for ev in story.events:
        row: dict[str, Any] = {
            "kind": ev.kind,
            "name": ev.name,
            "started_at": ev.start,
            "ended_at": ev.end,
        }
        if ev.input is not None:
            row["input"] = ev.input
        if ev.output is not None:
            row["output"] = ev.output
        if ev.tokens_in:
            row["tokens_in"] = ev.tokens_in
        if ev.tokens_out:
            row["tokens_out"] = ev.tokens_out
        if ev.status != "ok":
            row["status"] = ev.status
        if ev.error:
            row["error"] = ev.error
        rows.append(row)
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"


def _attr(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, str):
        return {"key": key, "value": {"stringValue": value}}
    return {"key": key, "value": {"stringValue": json.dumps(value, ensure_ascii=False)}}


def write_otel(story: Story) -> str:
    trace_id = "%032x" % random.Random(story.name).getrandbits(128)
    spans: list[dict[str, Any]] = []
    counter = 0

    def span_id() -> str:
        nonlocal counter
        counter += 1
        return "%016x" % counter

    root_id = span_id()
    first, last = story.events[0].start, story.events[-1].end
    spans.append(
        {
            "traceId": trace_id,
            "spanId": root_id,
            "name": "invoke_agent coding-agent",
            "kind": 1,
            "startTimeUnixNano": str(first * 1_000_000),
            "endTimeUnixNano": str(last * 1_000_000),
            "attributes": [
                _attr("gen_ai.operation.name", "invoke_agent"),
                _attr("gen_ai.agent.name", "coding-agent"),
                _attr(
                    "gen_ai.input.messages",
                    [{"role": "user", "parts": [{"type": "text", "content": story.task}]}],
                ),
            ],
            "status": {"code": "STATUS_CODE_UNSET"},
        }
    )
    pending_calls: dict[str, Ev] = {}
    for ev in story.events:
        base = {
            "traceId": trace_id,
            "spanId": span_id(),
            "parentSpanId": root_id,
            "kind": 1,
            "startTimeUnixNano": str(ev.start * 1_000_000),
            "endTimeUnixNano": str(ev.end * 1_000_000),
        }
        if ev.kind == "model_call":
            spans.append(
                {
                    **base,
                    "name": f"chat {MODEL}",
                    "attributes": [
                        _attr("gen_ai.operation.name", "chat"),
                        _attr("gen_ai.provider.name", "anthropic"),
                        _attr("gen_ai.request.model", MODEL),
                        _attr("gen_ai.response.model", MODEL),
                        _attr("gen_ai.usage.input_tokens", ev.tokens_in),
                        _attr("gen_ai.usage.output_tokens", ev.tokens_out),
                        _attr(
                            "gen_ai.input.messages",
                            [
                                {
                                    "role": "user",
                                    "parts": [{"type": "text", "content": "(conversation so far)"}],
                                }
                            ],
                        ),
                        _attr(
                            "gen_ai.output.messages",
                            [
                                {
                                    "role": "assistant",
                                    "parts": [{"type": "text", "content": ev.output}],
                                    "finish_reason": "stop",
                                }
                            ],
                        ),
                    ],
                    "status": {"code": "STATUS_CODE_UNSET"},
                }
            )
        elif ev.kind == "tool_call":
            pending_calls[ev.call_id or ""] = ev
        elif ev.kind == "tool_result":
            call = pending_calls.pop(ev.call_id or "", None)
            start = call.start if call else ev.start
            attrs = [
                _attr("gen_ai.operation.name", "execute_tool"),
                _attr("gen_ai.tool.name", ev.name),
                _attr("gen_ai.tool.type", "function"),
                _attr("gen_ai.tool.call.id", ev.call_id or ""),
            ]
            if call is not None:
                attrs.append(_attr("gen_ai.tool.call.arguments", call.input))
            if ev.output is not None:
                attrs.append(_attr("gen_ai.tool.call.result", ev.output))
            status = {"code": "STATUS_CODE_UNSET"}
            if ev.status == "error":
                status = {"code": "STATUS_CODE_ERROR", "message": ev.error or "tool failed"}
                attrs.append(_attr("error.type", (ev.error or "Error").split(":")[0]))
            spans.append(
                {
                    **base,
                    "startTimeUnixNano": str(start * 1_000_000),
                    "name": f"execute_tool {ev.name}",
                    "attributes": attrs,
                    "status": status,
                }
            )
        elif ev.kind == "error":
            spans.append(
                {
                    **base,
                    "name": ev.name,
                    "attributes": [_attr("error.type", "AgentError")],
                    "status": {"code": "STATUS_CODE_ERROR", "message": ev.error},
                }
            )
    doc = {
        "resourceSpans": [
            {
                "resource": {"attributes": [_attr("service.name", "coding-agent")]},
                "scopeSpans": [{"scope": {"name": "tests/fixtures/generate.py"}, "spans": spans}],
            }
        ]
    }
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


def write_langsmith(story: Story) -> str:
    rng = random.Random(story.name)

    def uid() -> str:
        return "%08x-%04x-4%03x-%04x-%012x" % (
            rng.getrandbits(32),
            rng.getrandbits(16),
            rng.getrandbits(12),
            rng.getrandbits(16),
            rng.getrandbits(48),
        )

    root_id = uid()
    children: list[dict[str, Any]] = []
    pending: dict[str, dict[str, Any]] = {}
    for ev in story.events:
        if ev.kind == "model_call":
            children.append(
                {
                    "id": uid(),
                    "parent_run_id": root_id,
                    "name": "ChatAnthropic",
                    "run_type": "llm",
                    "start_time": iso(ev.start),
                    "end_time": iso(ev.end),
                    "inputs": {
                        "messages": [
                            [{"type": "human", "data": {"content": "(conversation so far)"}}]
                        ]
                    },
                    "outputs": {
                        "generations": [[{"text": ev.output, "type": "ChatGeneration"}]],
                        "llm_output": {
                            "token_usage": {
                                "prompt_tokens": ev.tokens_in,
                                "completion_tokens": ev.tokens_out,
                            }
                        },
                    },
                    "error": None,
                    "extra": {"invocation_params": {"model": MODEL}},
                    "child_runs": [],
                }
            )
        elif ev.kind == "tool_call":
            run = {
                "id": uid(),
                "parent_run_id": root_id,
                "name": ev.name,
                "run_type": "tool",
                "start_time": iso(ev.start),
                "end_time": None,
                "inputs": ev.input,
                "outputs": None,
                "error": None,
                "extra": {},
                "child_runs": [],
            }
            pending[ev.call_id or ""] = run
            children.append(run)
        elif ev.kind == "tool_result":
            run = pending.pop(ev.call_id or "", None)
            if run is None:
                continue
            run["end_time"] = iso(ev.end)
            if ev.status == "error":
                run["error"] = ev.error or "tool failed"
                run["outputs"] = None
            else:
                run["outputs"] = {"output": ev.output}
        elif ev.kind == "error":
            children.append(
                {
                    "id": uid(),
                    "parent_run_id": root_id,
                    "name": ev.name,
                    "run_type": "chain",
                    "start_time": iso(ev.start),
                    "end_time": iso(ev.end),
                    "inputs": {},
                    "outputs": None,
                    "error": ev.error,
                    "extra": {},
                    "child_runs": [],
                }
            )
    root = {
        "id": root_id,
        "name": "AgentExecutor",
        "run_type": "chain",
        "session_id": uid(),
        "start_time": iso(story.events[0].start),
        "end_time": iso(story.events[-1].end),
        "inputs": {"input": story.task},
        "outputs": {"output": "(final answer)"},
        "error": None,
        "extra": {"metadata": {"generator": "tests/fixtures/generate.py"}},
        "child_runs": children,
    }
    return json.dumps(root, indent=1, ensure_ascii=False) + "\n"


def write_anthropic(story: Story) -> str:
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": story.task, "timestamp": iso(story.events[0].start - 1000)}
    ]
    i = 0
    evs = story.events
    while i < len(evs):
        ev = evs[i]
        if ev.kind == "model_call":
            content: list[dict[str, Any]] = [{"type": "text", "text": ev.output}]
            j = i + 1
            end = ev.end
            while j < len(evs) and evs[j].kind == "tool_call":
                c = evs[j]
                content.append(
                    {"type": "tool_use", "id": c.call_id, "name": c.name, "input": c.input}
                )
                end = c.end
                j += 1
            messages.append(
                {
                    "role": "assistant",
                    "content": content,
                    "timestamp": iso(ev.start),
                    "duration_ms": end - ev.start,
                    "model": MODEL,
                    "usage": {"input_tokens": ev.tokens_in, "output_tokens": ev.tokens_out},
                    "stop_reason": "tool_use" if len(content) > 1 else "end_turn",
                }
            )
            i = j
        elif ev.kind == "tool_result":
            block: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": ev.call_id,
                "content": ev.output if ev.output is not None else (ev.error or ""),
            }
            if ev.status == "error":
                block["is_error"] = True
            messages.append(
                {
                    "role": "user",
                    "content": [block],
                    "timestamp": iso(ev.start),
                    "duration_ms": ev.end - ev.start,
                }
            )
            i += 1
        elif ev.kind == "error":
            messages.append(
                {
                    "role": "assistant",
                    "content": [{"type": "text", "text": ev.error}],
                    "timestamp": iso(ev.start),
                    "duration_ms": ev.end - ev.start,
                    "stop_reason": "error",
                }
            )
            i += 1
        else:
            i += 1
    doc = {
        "model": MODEL,
        "system": "You are a coding agent. Finish the task.",
        "messages": messages,
        "name": story.name,
    }
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


WRITERS = {
    "jsonl": write_jsonl,
    "otel": write_otel,
    "langsmith": write_langsmith,
    "anthropic_messages": write_anthropic,
}
EXT = {"jsonl": ".jsonl", "otel": ".json", "langsmith": ".json", "anthropic_messages": ".json"}


def build_all() -> list[Story]:
    rng = random.Random(20261225)
    stories = [
        story_clean(rng),
        story_first_error(rng, "otel", "webhook", explicit=False),
        story_first_error(rng, "jsonl", "export", explicit=True),
        story_first_error(rng, "langsmith", "migrate", explicit=False),
        story_retry_loop(rng, "jsonl", "webhook"),
        story_retry_loop(rng, "anthropic_messages", "cache"),
        story_ignored_result(rng, "jsonl", "migrate"),
        story_ignored_result(rng, "otel", "export"),
        story_task_drift(rng, "jsonl", "webhook"),
        story_task_drift(rng, "langsmith", "cache"),
    ]
    for n, s in enumerate(stories, 1):
        s.name = f"{n:02d}-{s.name.split('-', 1)[-1] if s.name[:2].isdigit() else s.name}-{s.fmt}"
    return stories


def planted_index_after_conversion(story: Story, text: str) -> int | None:
    """Map the planted event index to a step index in the normalised run.

    A tool result converted from a span starts at the span's end, so match on
    kind, name and either timestamp rather than trusting that indices line up.
    """
    run = ingest.load(text, fmt=story.fmt, name=story.name)
    if story.planted_index is None:
        return None
    ev = story.events[story.planted_index]
    for s in run.steps:
        if s.kind == ev.kind and s.name == ev.name and s.started_at in (ev.start, ev.end):
            return s.index
    raise RuntimeError(f"{story.name}: planted event not found after conversion")


def generate(out: Path) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"generator": "tests/fixtures/generate.py", "seed": 20261225, "runs": []}
    for story in build_all():
        text = WRITERS[story.fmt](story)
        path = out / f"{story.name}{EXT[story.fmt]}"
        path.write_text(text, encoding="utf-8", newline="\n")
        planted = planted_index_after_conversion(story, text)
        run = ingest.load(text, fmt=story.fmt, name=story.name)
        found = find_failures(run)
        earliest = found["earliest"]
        expect_heuristic = story.planted
        ok = (earliest is None and planted is None) or (
            earliest is not None
            and planted is not None
            and earliest["step_index"] == planted
            and earliest["heuristic"] == expect_heuristic
        )
        if not ok:
            raise RuntimeError(
                f"{story.name}: planted {expect_heuristic}@{planted}, heuristics found {found}"
            )
        manifest["runs"].append(
            {
                "file": path.name,
                "format": story.fmt,
                "task": story.task,
                "step_count": len(run.steps),
                "planted": None
                if planted is None
                else {"heuristic": expect_heuristic, "step_index": planted},
                "all_findings": found["findings"],
                "notes": story.notes,
            }
        )
    (out.parent / "manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="regenerate to a temp dir and diff")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    if args.check:
        import filecmp
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_runs = Path(tmp) / "runs"
            generate(tmp_runs)
            committed = sorted(p.name for p in OUT.iterdir())
            fresh = sorted(p.name for p in tmp_runs.iterdir())
            if committed != fresh:
                print(f"file lists differ: {committed} vs {fresh}")
                return 1
            bad = [n for n in fresh if not filecmp.cmp(OUT / n, tmp_runs / n, shallow=False)]
            if bad or not filecmp.cmp(
                OUT.parent / "manifest.json", Path(tmp) / "manifest.json", shallow=False
            ):
                print(f"fixtures differ from generator output: {bad or 'manifest.json'}")
                return 1
            print("fixtures match the generator")
            return 0
    m = generate(Path(args.out))
    for r in m["runs"]:
        p = r["planted"]
        print(
            f"{r['file']:<40} {r['step_count']:>3} steps  planted: {p['heuristic'] + '@' + str(p['step_index']) if p else 'none'}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
