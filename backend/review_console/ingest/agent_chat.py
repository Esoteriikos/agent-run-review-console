"""Multi-agent chat logs (AutoGen, Magentic-One) to the internal model.

Shape: ``{"history": [{"content", "role", "name"}, ...], "question": "..."}``.
Every message is written by a named agent, so it becomes a model call under that
name. A code executor answers with ``exitcode: N``, which becomes a tool result,
failed when N is not 0. Messages from the person set the task.
"""

from __future__ import annotations

import re
from typing import Any

from ..model import Run, Step
from .common import stable_id

EXIT_RE = re.compile(r"\s*exitcode:\s*(-?\d+)")
PERSON = {"human", "user_proxy"}


def looks_like(doc: Any) -> bool:
    if not isinstance(doc, dict) or not isinstance(doc.get("history"), list):
        return False
    rows = doc["history"]
    return bool(rows) and all(isinstance(m, dict) and "content" in m and "role" in m for m in rows)


def convert(doc: dict[str, Any], *, name: str | None = None) -> Run:
    task = str(doc.get("question") or doc.get("task") or "")
    steps: list[Step] = []
    for i, m in enumerate(doc["history"]):
        speaker = str(m.get("name") or m["role"])
        content = m["content"]
        text = content if isinstance(content, str) else str(content)
        if speaker.lower() in PERSON:
            task = task or text
            continue
        exit_code = EXIT_RE.match(text)
        if exit_code or speaker == "Computer_terminal":
            failed = bool(exit_code) and exit_code.group(1) != "0"
            step = Step(
                index=len(steps),
                kind="tool_result",
                name=speaker,
                started_at=i * 1000,
                ended_at=i * 1000,
                status="error" if failed else "ok",
                output=text,
                error=text if failed else None,
            )
        else:
            step = Step(
                index=len(steps),
                kind="model_call",
                name=speaker,
                started_at=i * 1000,
                ended_at=i * 1000,
                output=text,
            )
        step.attributes = {"message_index": i}
        steps.append(step)
    run_id = str(doc.get("id") or stable_id("agent_chat", [s.to_dict() for s in steps]))
    return Run(
        id=run_id,
        name=name or str(doc.get("run_name") or run_id),
        task=task,
        source_format="agent_chat",
        steps=steps,
        metadata={"synthetic_times": True},
    )
