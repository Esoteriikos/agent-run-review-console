"""Word-level helpers shared by the rules and by the simple checks they are compared with.

Distinctive words are lower-cased runs of four or more word characters (dots,
slashes and dashes allowed, so paths and identifiers count) that are not in a
small stop-word list.
"""

from __future__ import annotations

import re
from typing import Any

from .model import Step, text_of

WORD_RE = re.compile(r"[a-z_][a-z0-9_./-]{3,}")

STOPWORDS = frozenset(
    """
    that this with from have will your into then than them they their there these those
    what when where which while would could should about after before being because
    does done each else every here just like make made more most much must need next
    only other over same some such take them then they thus very want were what
    also been both come each even file find first following give going good help
    into just keep know last left less line list look many need note now once
    please return right said same says seem self shall show since step still such sure
    text thing think three through time true turn under until upon used user uses
    using want well went were what whom whose will with within without work would
    tool call result output input error okay sure let me the and for you are not can
    """.split()
)

ACK_WORDS = (
    "error",
    "fail",
    "retry",
    "retrying",
    "again",
    "instead",
    "could not",
    "couldn't",
    "cannot",
    "can't",
    "unable",
    "not found",
    "missing",
    "fix",
    "problem",
    "issue",
    "exception",
    "denied",
    "timeout",
    "timed out",
    "wrong",
    "invalid",
)

ERROR_HINTS = ("error", "exception", "traceback", "failed", "not found", "denied", "timeout")


def distinctive_words(value: Any) -> set[str]:
    text = text_of(value).lower()
    return {w.strip("./-") for w in WORD_RE.findall(text)} - STOPWORDS - {""}


def is_error_result(step: Step) -> bool:
    if step.status == "error" or step.error:
        return True
    head = text_of(step.output)[:400].lower()
    return any(h in head for h in ERROR_HINTS)
