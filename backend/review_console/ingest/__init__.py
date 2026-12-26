"""Trace ingestion: detect the format of an upload and normalise it to a Run."""

from __future__ import annotations

import json
from typing import Any

from ..model import Run
from . import (
    agent_chat,
    anthropic_messages,
    jsonl_steps,
    langsmith,
    openai_messages,
    otel_genai,
)
from .checks import MALFORMED, TooManySteps, TraceError, check

__all__ = ["FORMATS", "TooManySteps", "TraceError", "detect", "load"]

FORMATS = (
    "jsonl",
    "otel",
    "langsmith",
    "anthropic_messages",
    "openai_messages",
    "agent_chat",
    "internal",
)


def detect(text: str) -> tuple[str, Any]:
    """Return (format, parsed document). Raises ValueError when nothing matches."""
    stripped = text.strip()
    if not stripped:
        raise ValueError("empty upload")
    doc: Any = None
    try:
        doc = json.loads(stripped)
    except json.JSONDecodeError:
        rows = jsonl_steps.parse_lines(stripped)
        if jsonl_steps.looks_like(rows):
            return "jsonl", rows
        raise ValueError("JSONL lines are not steps (each needs a known 'kind')") from None
    if isinstance(doc, dict) and jsonl_steps.looks_like([doc]):  # a file with one line
        return "jsonl", [doc]
    if isinstance(doc, dict) and doc.get("source_format") in FORMATS and "steps" in doc:
        return "internal", doc
    if otel_genai.looks_like(doc):
        return "otel", doc
    if langsmith.looks_like(doc):
        return "langsmith", doc
    if agent_chat.looks_like(doc):
        return "agent_chat", doc
    if openai_messages.looks_like(doc):
        return "openai_messages", doc
    if anthropic_messages.looks_like(doc):
        return "anthropic_messages", doc
    if (
        isinstance(doc, list)
        and doc
        and all(isinstance(r, dict) for r in doc)
        and jsonl_steps.looks_like(doc)
    ):
        return "jsonl", doc
    raise ValueError("unrecognised trace format")


def load(
    text: str, *, fmt: str | None = None, name: str | None = None, max_steps: int | None = None
) -> Run:
    """Normalise an uploaded document. ``fmt`` forces a format; otherwise detect.

    Raises ``TraceError`` for anything that is not a readable trace.
    """
    try:
        return check(_convert(text, fmt, name), max_steps)
    except TraceError:
        raise
    except RecursionError:
        raise TraceError("the document is nested too deeply") from None
    except KeyError as e:
        raise TraceError(f"a required field is missing: {e}") from e
    except MALFORMED as e:
        raise TraceError(str(e) or type(e).__name__) from e


def _convert(text: str, fmt: str | None, name: str | None) -> Run:
    if fmt in (None, "", "auto"):
        fmt, doc = detect(text)
    else:
        if fmt not in FORMATS:
            raise ValueError(f"unknown format {fmt!r}; expected one of {', '.join(FORMATS)}")
        if fmt == "jsonl":
            stripped = text.strip()
            doc = (
                json.loads(stripped)
                if stripped.startswith("[")
                else jsonl_steps.parse_lines(stripped)
            )
        else:
            doc = json.loads(text)
    if fmt == "jsonl":
        return jsonl_steps.convert(doc, name=name)
    if fmt == "otel":
        return otel_genai.convert(doc, name=name)
    if fmt == "langsmith":
        return langsmith.convert(doc, name=name)
    if fmt == "anthropic_messages":
        return anthropic_messages.convert(doc, name=name)
    if fmt == "openai_messages":
        return openai_messages.convert(doc, name=name)
    if fmt == "agent_chat":
        return agent_chat.convert(doc, name=name)
    run = Run.from_dict(doc)
    if name:
        run.name = name
    return run
