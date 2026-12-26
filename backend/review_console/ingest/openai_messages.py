"""OpenAI chat-completions transcripts to the internal model.

Shape: a list of messages, or ``{"messages": [...]}``, with the roles ``system``,
``user``, ``assistant`` and ``tool``. An assistant message becomes a model call,
each entry of its ``tool_calls`` a tool call, and each ``tool`` message a result.
What the user said becomes the input of the next model call, so a conversation
can still be followed. ``message_index`` keeps the position in the transcript.
"""

from __future__ import annotations

import json
from typing import Any

from ..model import Run, Step, parse_time_ms
from .common import files_from_tool, stable_id, to_int

ROLES = {"system", "developer", "user", "assistant", "tool", "function"}


def _messages(doc: Any) -> list[dict[str, Any]] | None:
    messages = doc.get("messages") if isinstance(doc, dict) else doc
    if not isinstance(messages, list) or not messages:
        return None
    if not all(isinstance(m, dict) and m.get("role") in ROLES for m in messages):
        return None
    return messages


def looks_like(doc: Any) -> bool:
    messages = _messages(doc)
    if messages is None:
        return False
    if isinstance(doc, list):
        return any("content" in m for m in messages)
    # A transcript with only user and assistant text could be either vendor's.
    return any(m["role"] not in ("user", "assistant") or m.get("tool_calls") for m in messages)


def _text(content: Any) -> str:
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return "" if content is None else str(content)


def _arguments(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def convert(doc: Any, *, name: str | None = None) -> Run:
    messages = _messages(doc)
    if messages is None:
        raise ValueError("no messages with OpenAI roles")
    top = doc if isinstance(doc, dict) else {}
    model = str(top.get("model") or "model")
    steps: list[Step] = []
    tools: dict[str, str] = {}
    heard: list[str] = []
    task = str(top.get("task") or "")
    system = ""
    has_times = any(m.get("timestamp") is not None for m in messages)
    for i, m in enumerate(messages):
        at = parse_time_ms(m.get("timestamp")) if has_times else i * 1000
        if has_times and not at and steps:
            at = steps[-1].ended_at
        role = m["role"]
        if role in ("system", "developer"):
            system = system or _text(m.get("content"))
        elif role == "user":
            text = _text(m.get("content"))
            task = task or text
            heard.append(text)
        elif role == "assistant":
            usage = m.get("usage") or {}
            steps.append(
                Step(
                    index=len(steps),
                    kind="model_call",
                    name=str(m.get("model") or model),
                    started_at=at,
                    ended_at=at,
                    input={"user": "\n".join(heard)} if heard else None,
                    output=_text(m.get("content")) or None,
                    tokens_in=to_int(usage.get("prompt_tokens")),
                    tokens_out=to_int(usage.get("completion_tokens")),
                    attributes={"message_index": i},
                )
            )
            heard = []
            for call in m.get("tool_calls") or []:
                function = call.get("function") or {}
                tool = str(function.get("name") or "tool")
                tools[str(call.get("id"))] = tool
                step = Step(
                    index=len(steps),
                    kind="tool_call",
                    name=tool,
                    started_at=at,
                    ended_at=at,
                    input=_arguments(function.get("arguments")),
                    attributes={"tool_call_id": call.get("id"), "message_index": i},
                )
                step.files = files_from_tool(tool, step.input)
                steps.append(step)
        else:
            text = _text(m.get("content"))
            # The format has no error flag. Tools report failure by starting with the word.
            failed = text.lstrip().lower().startswith(("error", "traceback"))
            steps.append(
                Step(
                    index=len(steps),
                    kind="tool_result",
                    name=str(m.get("name") or tools.get(str(m.get("tool_call_id")), "tool")),
                    started_at=at,
                    ended_at=at,
                    status="error" if failed else "ok",
                    output=text,
                    error=text if failed else None,
                    attributes={"tool_call_id": m.get("tool_call_id"), "message_index": i},
                )
            )
    run_id = str(top.get("id") or stable_id("openai", [s.to_dict() for s in steps]))
    metadata: dict[str, Any] = {"model": model}
    if not has_times:
        metadata["synthetic_times"] = True
    declared = [t.get("function") or {} for t in top.get("tools") or [] if isinstance(t, dict)]
    if declared:
        metadata["tools"] = {
            str(f["name"]): list((f.get("parameters") or {}).get("properties") or {})
            for f in declared
            if f.get("name")
        }
    if system:
        metadata["system"] = system[:20_000]
    return Run(
        id=run_id,
        name=name or str(top.get("name") or run_id),
        task=task,
        source_format="openai_messages",
        steps=steps,
        metadata=metadata,
    )
