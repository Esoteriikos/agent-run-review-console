"""What every trace must satisfy after conversion, whatever format it came in."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from ..model import STEP_KINDS, Run

# The largest integer a browser reads exactly. SQLite holds more.
MAX_INT = 2**53 - 1


class TraceError(ValueError):
    """The upload is not a trace this console can read. The message is for the person."""


class TooManySteps(TraceError):
    pass


# What converters raise on input of the wrong shape.
MALFORMED = (
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    OverflowError,
    RecursionError,
)


def _text(value: Any) -> str:
    """Text that can be stored and sent: half of a surrogate pair becomes ``?``."""
    return str(value).encode("utf-8", "replace").decode()


def _id(value: Any) -> str:
    """An id that fits in a URL path. A changed one gets a digest, so two stay two."""
    text = _text(value)
    fits = re.sub(r"[^\w.:@+=-]", "-", text)[:120]
    if fits == text and fits.strip("."):
        return text
    return f"{fits.strip('.')}-{hashlib.sha256(text.encode()).hexdigest()[:8]}"


def _finite(value: Any) -> Any:
    """JSON has no NaN or infinity, but Python reads and writes both."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_finite(v) for v in value]
    return value


def _clean(value: Any) -> Any:
    try:
        json.dumps(value, allow_nan=False)
        return value
    except ValueError:
        return _finite(value)


def check(run: Run, max_steps: int | None = None) -> Run:
    if not run.steps:
        raise TraceError("trace has no steps")
    if max_steps is not None and len(run.steps) > max_steps:
        raise TooManySteps(f"trace has {len(run.steps):,} steps, the limit is {max_steps:,}")
    if not isinstance(run.metadata, dict):
        raise TraceError("metadata is not an object")
    run.id, run.name, run.task = _id(run.id), _text(run.name), _text(run.task)
    run.metadata = _clean(run.metadata)
    for s in run.steps:
        if s.kind not in STEP_KINDS:
            raise TraceError(f"step {s.index}: unknown kind {s.kind!r}")
        for name in ("started_at", "ended_at", "tokens_in", "tokens_out"):
            value = getattr(s, name)
            if not isinstance(value, int) or abs(value) > MAX_INT:
                raise TraceError(f"step {s.index}: {name} is out of range")
        if s.status not in ("ok", "error"):
            raise TraceError(f"step {s.index}: unknown status {s.status!r}")
        if not isinstance(s.attributes, dict):
            raise TraceError(f"step {s.index}: attributes is not an object")
        for f in s.files:
            f.path = _text(f.path)
            f.before = None if f.before is None else _text(f.before)
            f.after = None if f.after is None else _text(f.after)
        s.name = _text(s.name)
        s.error = None if s.error is None else _text(s.error)
        s.input, s.output = _clean(s.input), _clean(s.output)
        s.attributes = _clean(s.attributes)
    if [s.index for s in run.steps] != list(range(len(run.steps))):
        raise TraceError("steps are not numbered 0, 1, 2 and so on")
    return run
