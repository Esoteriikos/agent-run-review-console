"""Steps JSONL: one step per line, the simplest format the console accepts.

Line shapes:

    {"run": {"id": "...", "name": "...", "task": "..."}}          # optional header
    {"kind": "model_call", "name": "model-id", "started_at": ..., "ended_at": ...,
     "input": ..., "output": ..., "tokens_in": 10, "tokens_out": 5}
    {"kind": "tool_call", "name": "read_file", "started_at": ..., "ended_at": ..., "input": {...}}
    {"kind": "tool_result", "name": "read_file", "started_at": ..., "ended_at": ...,
     "output": ..., "status": "error"}
    {"kind": "error", "name": "...", "started_at": ..., "error": "message"}

Timestamps may be epoch seconds, milliseconds, nanoseconds or ISO 8601.
"""

from __future__ import annotations

import json
from typing import Any

from ..model import STEP_KINDS, Run, Step, parse_time_ms
from .common import files_from_tool, looks_like_error, renumber, stable_id, to_int


def parse_lines(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError(f"line {n}: not JSON ({e.msg})") from e
    return rows


def looks_like(rows: list[dict[str, Any]]) -> bool:
    body = [r for r in rows if "run" not in r or "kind" in r]
    return bool(body) and all(r.get("kind") in STEP_KINDS for r in body)


def convert(rows: list[dict[str, Any]], *, name: str | None = None) -> Run:
    header: dict[str, Any] = {}
    steps: list[Step] = []
    for r in rows:
        if "run" in r and "kind" not in r:
            header = dict(r["run"]) if isinstance(r["run"], dict) else {}
            continue
        kind = r.get("kind")
        if kind not in STEP_KINDS:
            raise ValueError(f"unknown step kind {kind!r}")
        started = parse_time_ms(r.get("started_at", r.get("start", r.get("ts"))))
        ended = parse_time_ms(r.get("ended_at", r.get("end"))) or started
        status = r.get("status") or ("error" if kind == "error" or r.get("error") else "ok")
        if kind == "tool_result" and status == "ok" and r.get("is_error"):
            status = "error"
        output = r.get("output")
        error = r.get("error")
        if (
            status == "error"
            and error is None
            and kind == "tool_result"
            and looks_like_error(output)
        ):
            error = output if isinstance(output, str) else json.dumps(output)[:500]
        step = Step(
            index=len(steps),
            kind=kind,
            name=str(r.get("name") or kind),
            started_at=started,
            ended_at=ended,
            status="error" if status == "error" else "ok",
            input=r.get("input"),
            output=output,
            tokens_in=to_int(r.get("tokens_in")),
            tokens_out=to_int(r.get("tokens_out")),
            error=error,
            attributes={k: v for k, v in r.items() if k.startswith("x_")},
        )
        if kind == "tool_call":
            step.files = files_from_tool(step.name, step.input)
        if r.get("files"):
            from ..model import FileChange

            step.files = [FileChange(**f) for f in r["files"]]
        steps.append(step)
    renumber(steps)
    task = str(header.get("task") or "")
    run_id = str(header.get("id") or stable_id("jsonl", [s.to_dict() for s in steps]))
    return Run(
        id=run_id,
        name=name or str(header.get("name") or run_id),
        task=task,
        source_format="jsonl",
        steps=steps,
        metadata={k: v for k, v in header.items() if k not in ("id", "name", "task")},
    )
