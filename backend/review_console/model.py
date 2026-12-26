"""Internal model every trace format is normalised into.

A Run is an ordered list of Steps. Times are milliseconds since the Unix epoch
so the frontend can draw them on one axis without parsing dates.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

StepKind = Literal["model_call", "tool_call", "tool_result", "error"]
StepStatus = Literal["ok", "error"]

STEP_KINDS: tuple[str, ...] = ("model_call", "tool_call", "tool_result", "error")


@dataclass
class FileChange:
    """A file a step touched, with content before and after when known."""

    path: str
    before: str | None = None
    after: str | None = None


@dataclass
class Step:
    index: int
    kind: StepKind
    name: str
    started_at: int
    ended_at: int
    status: StepStatus = "ok"
    input: Any = None
    output: Any = None
    tokens_in: int = 0
    tokens_out: int = 0
    error: str | None = None
    files: list[FileChange] = field(default_factory=list)
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> int:
        return max(0, self.ended_at - self.started_at)

    def outline(self) -> dict[str, Any]:
        """What the timeline and the step list draw, without the content."""
        return {
            "index": self.index,
            "kind": self.kind,
            "name": self.name,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
        }

    def to_dict(self) -> dict[str, Any]:
        # Not dataclasses.asdict: it copies every nested value, which is slow on long runs.
        return {
            **self.outline(),
            "input": self.input,
            "output": self.output,
            "error": self.error,
            "files": [vars(f) for f in self.files],
            "attributes": self.attributes,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Step:
        d = {k: v for k, v in d.items() if k != "duration_ms"}
        d["files"] = [FileChange(**f) for f in d.get("files", [])]
        return cls(**d)


@dataclass
class Run:
    id: str
    name: str
    task: str
    source_format: str
    steps: list[Step] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def started_at(self) -> int:
        return min((s.started_at for s in self.steps), default=0)

    @property
    def ended_at(self) -> int:
        return max((s.ended_at for s in self.steps), default=0)

    @property
    def tokens_in(self) -> int:
        return sum(s.tokens_in for s in self.steps)

    @property
    def tokens_out(self) -> int:
        return sum(s.tokens_out for s in self.steps)

    @property
    def error_count(self) -> int:
        return sum(1 for s in self.steps if s.status == "error" or s.kind == "error")

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "task": self.task,
            "source_format": self.source_format,
            "step_count": len(self.steps),
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_ms": max(0, self.ended_at - self.started_at),
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "error_count": self.error_count,
            "metadata": self.metadata,
        }

    def to_dict(self) -> dict[str, Any]:
        d = self.summary()
        d["steps"] = [s.to_dict() for s in self.steps]
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Run:
        return cls(
            id=d["id"],
            name=d["name"],
            task=d.get("task", ""),
            source_format=d.get("source_format", "internal"),
            steps=[Step.from_dict(s) for s in d.get("steps", [])],
            metadata=d.get("metadata", {}),
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


def parse_time_ms(value: Any) -> int:
    """Accept epoch seconds, epoch milliseconds, epoch nanoseconds or ISO 8601."""
    if value is None:
        return 0
    if isinstance(value, bool):
        return 0
    if isinstance(value, int | float):
        v = float(value)
        if v > 1e16:  # nanoseconds
            return int(v / 1e6)
        if v > 1e11:  # milliseconds
            return int(v)
        return int(v * 1000)  # seconds
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return 0
        try:
            return parse_time_ms(float(s))
        except ValueError:
            pass
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return int(dt.timestamp() * 1000)
    raise ValueError(f"cannot parse time: {value!r}")


def text_of(value: Any) -> str:
    """Flatten any JSON-ish value to text for word-level heuristics."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, int | float | bool):
        return str(value)
    if isinstance(value, dict):
        return " ".join(f"{k} {text_of(v)}" for k, v in value.items())
    if isinstance(value, list | tuple):
        return " ".join(text_of(v) for v in value)
    return str(value)
