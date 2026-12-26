"""Helpers shared by the format converters."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ..model import FileChange, Step

PATH_KEYS = ("path", "file_path", "filepath", "filename", "file")
CONTENT_KEYS = ("content", "new_text", "new_string", "new_content", "text")
BEFORE_KEYS = ("old_text", "old_string", "old_content", "previous")

ERROR_WORDS = ("error", "exception", "traceback", "failed", "not found", "denied", "timeout")


def files_from_tool(name: str, args: Any, result: Any = None) -> list[FileChange]:
    """Guess which files a tool call touched from its arguments.

    Recognises the common write/edit shapes: a path key plus new content, and
    optionally old content. Read-only tools with a path produce an entry with
    no before/after so the inspector can still list the file.
    """
    if not isinstance(args, dict):
        return []
    path = next((str(args[k]) for k in PATH_KEYS if isinstance(args.get(k), str)), None)
    if not path:
        return []
    after = next((args[k] for k in CONTENT_KEYS if isinstance(args.get(k), str)), None)
    before = next((args[k] for k in BEFORE_KEYS if isinstance(args.get(k), str)), None)
    if after is None and before is None:
        if isinstance(result, dict):
            before = result.get("before") if isinstance(result.get("before"), str) else None
            after = result.get("after") if isinstance(result.get("after"), str) else None
        if after is None and before is None:
            return [FileChange(path=path)]
    return [FileChange(path=path, before=before, after=after)]


def looks_like_error(value: Any) -> bool:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    head = text[:400].lower()
    return any(w in head for w in ERROR_WORDS)


def stable_id(*parts: Any) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:12]


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def renumber(steps: list[Step]) -> list[Step]:
    """Sort by start time (stable) and assign indices 0..n-1."""
    steps.sort(key=lambda s: s.started_at)
    for i, s in enumerate(steps):
        s.index = i
    return steps


def first_user_text(messages: Any) -> str:
    """Pull the first user-authored text out of a messages list of any common shape."""
    if not isinstance(messages, list):
        return ""
    for m in messages:
        if not isinstance(m, dict):
            continue
        if m.get("role") not in ("user", "human", None):
            continue
        content = m.get("content", m.get("text", m.get("parts")))
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            for block in content:
                if isinstance(block, str):
                    return block
                if isinstance(block, dict):
                    if block.get("type") in (None, "text") and isinstance(block.get("text"), str):
                        return block["text"]
                    if isinstance(block.get("content"), str):
                        return block["content"]
    return ""
