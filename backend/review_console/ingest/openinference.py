"""OpenInference spans to the internal model.

OpenInference is the other common attribute set for LLM spans in OpenTelemetry
(Phoenix, smolagents, LlamaIndex, Patronus). ``openinference.span.kind`` decides
the step: ``LLM`` is a model call, ``TOOL`` a tool call and its result, ``AGENT``
the container that carries the task. ``CHAIN`` spans mostly repeat what their
children say and are dropped, with two exceptions:

- a smolagents action step (its input holds ``memory_step``) runs the code the
  model wrote, and the output of that code appears nowhere else, so it becomes a
  ``run_code`` result;
- a failed span whose children all succeeded holds the only record of the
  failure, so it becomes an error step.
"""

from __future__ import annotations

import json
from typing import Any

from ..model import Step
from .common import files_from_tool, to_int

KIND = "openinference.span.kind"


def is_span(attributes: dict[str, Any]) -> bool:
    return KIND in attributes


def _json(v: Any) -> Any:
    if isinstance(v, str) and v.strip()[:1] in ("{", "["):
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return v
    return v


def task_of(attributes: dict[str, Any]) -> str:
    value = _json(attributes.get("input.value"))
    if isinstance(value, dict):
        for key in ("task", "input", "question", "query"):
            if isinstance(value.get(key), str):
                return value[key]
    return value if isinstance(value, str) else ""


def tools_of(attributes: dict[str, Any]) -> dict[str, list[str]]:
    """Declared tools and the names of their parameters."""
    out: dict[str, list[str]] = {}
    for key, value in attributes.items():
        if key.startswith("llm.tools.") and key.endswith(".tool.json_schema"):
            schema = _json(value)
            function = schema.get("function", schema) if isinstance(schema, dict) else {}
            if function.get("name"):
                parameters = function.get("parameters") or {}
                out[str(function["name"])] = list(parameters.get("properties") or {})
    return out


def _messages(attributes: dict[str, Any], prefix: str) -> list[dict[str, Any]]:
    """Rebuild ``llm.input_messages.<n>.message.<field>`` into a list of messages."""
    out: dict[int, dict[str, Any]] = {}
    start = f"{prefix}."
    for key, value in attributes.items():
        if not key.startswith(start):
            continue
        number, _, field = key[len(start) :].partition(".message.")
        if number.isdigit() and field:
            out.setdefault(int(number), {})[field] = value
    return [out[n] for n in sorted(out)]


def _output(attributes: dict[str, Any]) -> Any:
    value = _json(attributes.get("output.value"))
    if isinstance(value, dict) and "role" in value:
        calls = [c.get("function", c) for c in value.get("tool_calls") or [] if isinstance(c, dict)]
        text = value.get("content")
        if not calls:
            return text
        called = [{"name": c.get("name"), "arguments": c.get("arguments")} for c in calls]
        return {"content": text, "tool_calls": called} if text else {"tool_calls": called}
    if value is None:
        return _messages(attributes, "llm.output_messages") or None
    return value


def _arguments(attributes: dict[str, Any]) -> Any:
    value = _json(attributes.get("input.value"))
    if isinstance(value, dict) and "kwargs" in value and "args" in value:
        if value["args"] and not value["kwargs"]:
            return {"args": value["args"]}
        return {**value["kwargs"], **({"args": value["args"]} if value["args"] else {})}
    return value


def steps_of(
    span: dict[str, Any],
    a: dict[str, Any],
    *,
    start: int,
    end: int,
    error: str | None,
    child_failed: bool,
) -> list[Step]:
    """Steps for one span. ``error`` is None when the span succeeded."""
    kind = str(a.get(KIND)).upper()
    status = "ok" if error is None else "error"
    if kind == "LLM":
        messages = _json(a.get("input.value"))
        if isinstance(messages, dict) and "messages" in messages:
            messages = messages["messages"]
        return [
            Step(
                index=0,
                kind="model_call",
                name=str(a.get("llm.model_name") or span.get("name") or "model"),
                started_at=start,
                ended_at=end,
                status=status,
                input=messages or _messages(a, "llm.input_messages") or None,
                output=_output(a),
                tokens_in=to_int(a.get("llm.token_count.prompt")),
                tokens_out=to_int(a.get("llm.token_count.completion")),
                error=error,
            )
        ]
    if kind in ("TOOL", "RETRIEVER"):
        tool = str(a.get("tool.name") or span.get("name") or "tool")
        args = _arguments(a)
        result = _json(a.get("output.value"))
        call = Step(
            index=0, kind="tool_call", name=tool, started_at=start, ended_at=end, input=args
        )
        call.files = files_from_tool(tool, args, result)
        answer = Step(
            index=0,
            kind="tool_result",
            name=tool,
            started_at=end,
            ended_at=end,
            status=status,
            output=result,
            error=error,
        )
        return [call, answer]
    if error is not None and not child_failed:
        name = str(span.get("name") or "error")
        return [
            Step(
                index=0,
                kind="error",
                name=name,
                started_at=end,
                ended_at=end,
                status="error",
                error=error or name,
            )
        ]
    if kind == "CHAIN" and '"memory_step"' in str(a.get("input.value"))[:40]:
        output = a.get("output.value")
        if output:
            return [
                Step(
                    index=0,
                    kind="tool_result",
                    name="run_code",
                    started_at=end,
                    ended_at=end,
                    output=output,
                )
            ]
    return []
