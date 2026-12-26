"""Anthropic Messages API transcript to the internal model.

Shape: ``{"model": "...", "system": "...", "messages": [...]}`` where each
message has ``role`` and ``content`` (a string or a list of blocks of type
``text``, ``tool_use`` or ``tool_result``). Each assistant message becomes a
model call, each ``tool_use`` block a tool call, each ``tool_result`` block a
tool result (``is_error`` marks it). Optional per-message ``timestamp`` and
``usage`` fields are used when present; without timestamps the steps are
spaced one second apart and ``metadata.synthetic_times`` is set.
"""

from __future__ import annotations

from typing import Any

from ..model import Run, Step, parse_time_ms
from .common import files_from_tool, first_user_text, renumber, stable_id, to_int


def looks_like(doc: Any) -> bool:
    if not isinstance(doc, dict) or not isinstance(doc.get("messages"), list):
        return False
    msgs = doc["messages"]
    return bool(msgs) and all(isinstance(m, dict) and "role" in m for m in msgs)


def _blocks(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [b if isinstance(b, dict) else {"type": "text", "text": str(b)} for b in content]
    return []


def convert(doc: dict[str, Any], *, name: str | None = None) -> Run:
    messages = doc["messages"]
    model = str(doc.get("model") or "model")
    steps: list[Step] = []
    synthetic = False
    cursor = 0
    pending_calls: dict[str, str] = {}
    for i, m in enumerate(messages):
        ts = m.get("timestamp", m.get("created_at"))
        if ts is None:
            synthetic = True
            start = cursor
        else:
            start = parse_time_ms(ts)
        dur = to_int(m.get("duration_ms"), 1000 if synthetic else 0)
        end = start + dur
        cursor = end + (1000 if synthetic else 0)
        blocks = _blocks(m.get("content"))
        usage = m.get("usage") or {}
        if m.get("role") == "assistant":
            texts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
            tool_uses = [b for b in blocks if b.get("type") == "tool_use"]
            steps.append(
                Step(
                    index=0,
                    kind="model_call",
                    name=str(m.get("model") or model),
                    started_at=start,
                    ended_at=end,
                    input={"message_index": i, "turn": len(steps)},
                    output="\n".join(t for t in texts if t) if texts else None,
                    tokens_in=to_int(usage.get("input_tokens")),
                    tokens_out=to_int(usage.get("output_tokens")),
                    status="error" if m.get("stop_reason") == "error" else "ok",
                    attributes={"stop_reason": m.get("stop_reason")},
                )
            )
            for tu in tool_uses:
                tool = str(tu.get("name") or "tool")
                pending_calls[str(tu.get("id"))] = tool
                call = Step(
                    index=0,
                    kind="tool_call",
                    name=tool,
                    started_at=end,
                    ended_at=end,
                    input=tu.get("input"),
                    attributes={"tool_call_id": tu.get("id")},
                )
                call.files = files_from_tool(tool, tu.get("input"))
                steps.append(call)
        else:
            for b in blocks:
                if b.get("type") != "tool_result":
                    continue
                tool = pending_calls.get(str(b.get("tool_use_id")), "tool")
                content = b.get("content")
                if isinstance(content, list):
                    content = "\n".join(
                        c.get("text", "")
                        for c in content
                        if isinstance(c, dict) and c.get("type") == "text"
                    )
                is_err = bool(b.get("is_error"))
                steps.append(
                    Step(
                        index=0,
                        kind="tool_result",
                        name=tool,
                        started_at=start,
                        ended_at=end,
                        status="error" if is_err else "ok",
                        output=content,
                        error=(content if isinstance(content, str) else None) if is_err else None,
                        attributes={"tool_call_id": b.get("tool_use_id")},
                    )
                )
    renumber(steps)
    task = first_user_text(messages)
    run_id = str(doc.get("id") or stable_id("anthropic", [s.to_dict() for s in steps]))
    meta: dict[str, Any] = {"model": model}
    if synthetic:
        meta["synthetic_times"] = True
    if doc.get("system"):
        meta["system"] = (
            doc["system"] if isinstance(doc["system"], str) else str(doc["system"])[:2000]
        )
    return Run(
        id=run_id,
        name=name or str(doc.get("name") or run_id),
        task=task,
        source_format="anthropic_messages",
        steps=steps,
        metadata=meta,
    )
