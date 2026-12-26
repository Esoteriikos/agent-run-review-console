"""OpenTelemetry spans (JSON) to the internal model.

Accepts three shapes, each with spans in a flat list or nested in ``child_spans``:

- a JSON list of spans;
- an OTLP/JSON export: ``{"resourceSpans": [{"scopeSpans": [{"spans": [...]}]}]}``;
- a wrapper: ``{"spans": [...], "task": "...", "name": "..."}``.

A span is read through its ``attributes`` (either a dict or the OTLP list of
``{"key", "value": {"stringValue": ...}}``) using the GenAI semantic
conventions: ``gen_ai.operation.name`` decides the kind (``chat``,
``text_completion``, ``generate_content`` are model calls; ``execute_tool`` is
a tool call followed by its result; ``invoke_agent`` is the container that
carries the task). Token counts come from ``gen_ai.usage.input_tokens`` and
``gen_ai.usage.output_tokens``. Span status ``ERROR`` marks the step as an
error, and spans whose name or ``error.type`` says error with no other
operation become error steps. Spans that carry ``openinference.span.kind``
instead are read by ``openinference``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ..model import Run, Step, parse_time_ms
from . import openinference
from .common import files_from_tool, first_user_text, renumber, stable_id, to_int

MODEL_OPS = {"chat", "text_completion", "generate_content", "embeddings"}
TOOL_OPS = {"execute_tool"}
AGENT_OPS = {"invoke_agent", "create_agent"}

DURATION_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?$")


def _unwrap_value(v: Any) -> Any:
    if not isinstance(v, dict):
        return v
    for k in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if k in v:
            val = v[k]
            if k == "intValue":
                return to_int(val)
            return val
    if "arrayValue" in v:
        return [_unwrap_value(x) for x in v["arrayValue"].get("values", [])]
    if "kvlistValue" in v:
        return {kv["key"]: _unwrap_value(kv["value"]) for kv in v["kvlistValue"].get("values", [])}
    return v


def attributes_of(span: dict[str, Any]) -> dict[str, Any]:
    attrs = span.get("attributes", span.get("span_attributes", {}))
    if isinstance(attrs, list):
        return {a["key"]: _unwrap_value(a.get("value")) for a in attrs if "key" in a}
    return dict(attrs) if isinstance(attrs, dict) else {}


def _maybe_json(v: Any) -> Any:
    if isinstance(v, str):
        s = v.strip()
        if s[:1] in "[{":
            try:
                return json.loads(s)
            except json.JSONDecodeError:
                return v
    return v


def _flatten(spans: list[Any]) -> list[dict[str, Any]]:
    """Parents before children, without recursion so a deep trace cannot overflow the stack."""
    out: list[dict[str, Any]] = []
    stack = list(reversed(spans))
    while stack:
        span = stack.pop()
        if isinstance(span, dict):
            out.append(span)
            stack.extend(reversed(span.get("child_spans") or []))
    return out


def extract_spans(doc: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return (spans, wrapper metadata) from any accepted shape."""
    if isinstance(doc, list):
        return _flatten(doc), {}
    if not isinstance(doc, dict):
        raise ValueError("OTel document must be a list or object")
    if "resourceSpans" in doc:
        spans: list[dict[str, Any]] = []
        for rs in doc["resourceSpans"]:
            for ss in rs.get("scopeSpans", rs.get("instrumentationLibrarySpans", [])):
                spans.extend(ss.get("spans", []))
        return spans, {}
    if "spans" in doc:
        meta = {k: v for k, v in doc.items() if k != "spans"}
        return _flatten(doc["spans"]), meta
    raise ValueError("no spans found")


def looks_like(doc: Any) -> bool:
    try:
        spans, _ = extract_spans(doc)
    except ValueError:
        return False
    if not spans:
        return False
    if any(openinference.is_span(attributes_of(s)) for s in spans[:50]):
        return True
    sample = spans[: min(len(spans), 20)]
    hits = 0
    for s in sample:
        a = attributes_of(s)
        if any(k.startswith("gen_ai.") for k in a) or "spanId" in s or "startTimeUnixNano" in s:
            hits += 1
    return hits >= max(1, len(sample) // 2)


def _span_times(span: dict[str, Any]) -> tuple[int, int]:
    """Start and end in ms. ``*UnixNano`` fields are always nanoseconds; others are guessed."""
    if "startTimeUnixNano" in span:
        start = int(span["startTimeUnixNano"]) // 1_000_000
        end = int(span.get("endTimeUnixNano") or span["startTimeUnixNano"]) // 1_000_000
        return start, end
    if "timestamp" in span and "duration" in span:
        start = parse_time_ms(span["timestamp"])
        m = DURATION_RE.match(str(span["duration"]))
        hours, minutes, seconds = (float(x or 0) for x in m.groups()) if m else (0, 0, 0)
        return start, start + round((hours * 3600 + minutes * 60 + seconds) * 1000)
    start = parse_time_ms(span.get("start_time", span.get("startTime")))
    end = parse_time_ms(span.get("end_time", span.get("endTime"))) or start
    return start, end


def _status_is_error(span: dict[str, Any]) -> bool:
    st = span.get("status")
    if isinstance(st, dict):
        code = st.get("code")
        return code in ("STATUS_CODE_ERROR", "ERROR", 2, "2")
    if st is None:
        st = span.get("status_code")
    return st in ("ERROR", "Error", "error", 2)


def _status_message(span: dict[str, Any]) -> str | None:
    st = span.get("status")
    if isinstance(st, dict) and st.get("message"):
        return str(st["message"])
    if span.get("status_message"):
        return str(span["status_message"])
    for ev in span.get("events") or []:
        message = attributes_of(ev).get("exception.message") if isinstance(ev, dict) else None
        if message:
            return str(message)
    return None


def _span_id(span: dict[str, Any]) -> str:
    return str(span.get("spanId") or span.get("span_id") or "")


def _parent_id(span: dict[str, Any]) -> str:
    return str(span.get("parentSpanId") or span.get("parent_span_id") or "")


def _events_text(span: dict[str, Any], names: tuple[str, ...]) -> Any:
    for ev in span.get("events", []) or []:
        if ev.get("name") in names:
            a = attributes_of(ev)
            return _maybe_json(a.get("gen_ai.event.content") or a.get("content") or a)
    return None


def convert(doc: Any, *, name: str | None = None) -> Run:
    spans, meta = extract_spans(doc)
    steps: list[Step] = []
    task = str(meta.get("task") or "")
    run_name = name or str(meta.get("name") or "")
    tools: dict[str, list[str]] = {}
    failed_children = {_parent_id(s) for s in spans if _status_is_error(s)}
    child_outputs = {(_parent_id(s), attributes_of(s).get("output.value")) for s in spans}
    for span in spans:
        a = attributes_of(span)
        span_name = span.get("name") or span.get("span_name")
        if openinference.is_span(a):
            tools.update(openinference.tools_of(a))
            if a[openinference.KIND] == "AGENT" and not task:
                task = openinference.task_of(a)
                run_name = run_name or str(span_name or "")
            start, end = _span_times(span)
            error = (_status_message(span) or "") if _status_is_error(span) else None
            made = openinference.steps_of(
                {"name": span_name},
                a,
                start=start,
                end=end,
                error=error,
                child_failed=_span_id(span) in failed_children,
            )
            if len(made) == 1 and made[0].name == "run_code":
                if (_span_id(span), made[0].output) in child_outputs:
                    continue  # the tool's own span already says this
            for step in made:
                step.attributes["span_id"] = _span_id(span)
                step.attributes["parent_id"] = _parent_id(span)
            steps.extend(made)
            continue
        op = a.get("gen_ai.operation.name")
        start, end = _span_times(span)
        is_err = _status_is_error(span)
        err_msg = _status_message(span) or (str(a["error.type"]) if a.get("error.type") else None)
        tokens_in = to_int(a.get("gen_ai.usage.input_tokens", a.get("gen_ai.usage.prompt_tokens")))
        tokens_out = to_int(
            a.get("gen_ai.usage.output_tokens", a.get("gen_ai.usage.completion_tokens"))
        )
        extra = {k: v for k, v in a.items() if not k.startswith("gen_ai.")}

        if op in AGENT_OPS:
            if not task:
                msgs = _maybe_json(a.get("gen_ai.input.messages")) or _events_text(
                    span, ("gen_ai.user.message", "gen_ai.content.prompt")
                )
                task = first_user_text(msgs) if isinstance(msgs, list) else str(msgs or "")
            if not run_name:
                run_name = str(a.get("gen_ai.agent.name") or span.get("name") or "")
            continue

        if op in MODEL_OPS:
            inp = _maybe_json(a.get("gen_ai.input.messages")) or _events_text(
                span, ("gen_ai.user.message", "gen_ai.content.prompt", "gen_ai.system.message")
            )
            out = _maybe_json(a.get("gen_ai.output.messages")) or _events_text(
                span, ("gen_ai.choice", "gen_ai.content.completion", "gen_ai.assistant.message")
            )
            steps.append(
                Step(
                    index=0,
                    kind="model_call",
                    name=str(
                        a.get("gen_ai.response.model")
                        or a.get("gen_ai.request.model")
                        or span.get("name")
                    ),
                    started_at=start,
                    ended_at=end,
                    status="error" if is_err else "ok",
                    input=inp,
                    output=out,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    error=err_msg if is_err else None,
                    attributes=extra,
                )
            )
            continue

        if op in TOOL_OPS:
            tool = str(a.get("gen_ai.tool.name") or span.get("name"))
            args = _maybe_json(a.get("gen_ai.tool.call.arguments"))
            result = _maybe_json(a.get("gen_ai.tool.call.result"))
            call = Step(
                index=0,
                kind="tool_call",
                name=tool,
                started_at=start,
                ended_at=end,
                input=args,
                attributes={**extra, "tool_call_id": a.get("gen_ai.tool.call.id")},
            )
            call.files = files_from_tool(tool, args, result)
            steps.append(call)
            steps.append(
                Step(
                    index=0,
                    kind="tool_result",
                    name=tool,
                    started_at=end,
                    ended_at=end,
                    status="error" if is_err else "ok",
                    output=result,
                    error=(err_msg or (result if isinstance(result, str) else None))
                    if is_err
                    else None,
                    attributes={"tool_call_id": a.get("gen_ai.tool.call.id")},
                )
            )
            continue

        if is_err or a.get("error.type"):
            steps.append(
                Step(
                    index=0,
                    kind="error",
                    name=str(span.get("name") or "error"),
                    started_at=start,
                    ended_at=end,
                    status="error",
                    error=err_msg or str(span.get("name")),
                    attributes=extra,
                )
            )
        # Spans with no GenAI meaning (HTTP, internal) are dropped.

    renumber(steps)
    run_id = str(meta.get("id") or stable_id("otel", [s.to_dict() for s in steps]))
    return Run(
        id=run_id,
        name=run_name or run_id,
        task=task,
        source_format="otel",
        steps=steps,
        metadata={
            **{k: v for k, v in meta.items() if k not in ("id", "name", "task")},
            **({"tools": tools} if tools else {}),
        },
    )
