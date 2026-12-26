"""How much text must be read to confirm the first bad step: raw file or console.

    uv run --project backend python study/reading_cost.py

Three readers look for the known bad step of each sample run. Each stops once it
has read the evidence: the bad step and the steps that show it is bad (the model call
behind a failed tool, the third call of a loop, the model output that ignores a
result, the second off-task output).

- top to bottom: reads the raw file from the start.
- search, then read: visits every round that contains an error word, in file
  order. When no hit is in the bad step's round, it falls back to reading from
  the top. ``"error": null`` is not counted as a hit.
- console: presses "jump to likely failure", reads the reason and the evidence
  steps in the inspector.

A round is a model call and the tool calls and results that follow it. Counts
are characters, so the result does not depend on the machine.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "backend"))

from review_console import ingest  # noqa: E402
from review_console.model import Run, Step  # noqa: E402
from review_console.rules import find_failures  # noqa: E402

SEARCH = re.compile(r"error|exception|traceback|fail|denied|not found|timeout", re.IGNORECASE)
NULL_ERROR = re.compile(r'"error": null')


def timestamp_text(ms: int, fmt: str) -> str:
    """The start time as it is written in the raw file."""
    if fmt == "jsonl":
        return f'"started_at": {ms}'
    if fmt == "otel":
        return f'"startTimeUnixNano": "{ms * 1_000_000}"'
    iso = datetime.fromtimestamp(ms / 1000, tz=UTC).isoformat().replace("+00:00", "Z")
    return f'"start_time": "{iso}"' if fmt == "langsmith" else f'"timestamp": "{iso}"'


def round_offsets(run: Run, raw: str) -> list[tuple[int, int]]:
    """(step index of the model call, offset of its record) for every round, in order."""
    out = []
    for s in run.steps:
        if s.kind != "model_call":
            continue
        # The container of a span or run tree repeats the first start time, so take the last match.
        at = raw.rfind(timestamp_text(s.started_at, run.source_format))
        if at < 0:
            raise RuntimeError(f"{run.name}: step {s.index} not found in the raw file")
        out.append((s.index, at))
    if [o for _, o in out] != sorted(o for _, o in out):
        raise RuntimeError(f"{run.name}: records are not in file order")
    return out


def evidence(finding: dict[str, Any]) -> list[int]:
    """The step to blame, the step that shows it, and at most two more calls of a loop."""
    return sorted({finding["step_index"], finding["evidence_index"], *finding["related"][:2]})


def shown_in_inspector(step: Step) -> int:
    def text(v: Any) -> str:
        if v is None:
            return ""
        return v if isinstance(v, str) else json.dumps(v, indent=2, ensure_ascii=False)

    files = sum(len(f.path) + len(f.before or "") + len(f.after or "") for f in step.files)
    return len(text(step.input)) + len(text(step.output)) + len(step.error or "") + files


def measure(entry: dict[str, Any]) -> dict[str, Any]:
    raw = (FIXTURES / "runs" / entry["file"]).read_text(encoding="utf-8")
    run = ingest.load(raw, name=Path(entry["file"]).stem)
    rounds = round_offsets(run, raw)
    bounds = [o for _, o in rounds] + [len(raw)]

    def round_of_step(index: int) -> int:
        return max(n for n, (i, _) in enumerate(rounds) if i <= index)

    def round_of_offset(offset: int) -> int:
        return max((n for n, (_, o) in enumerate(rounds) if o <= offset), default=0)

    known = entry["planted"]
    finding = find_failures(run)["jump"]
    if finding is None or known["step_index"] not in evidence(finding):
        raise RuntimeError(f"{run.name}: the console does not point at the known step")
    steps = evidence(finding)

    top_down = bounds[round_of_step(steps[-1]) + 1]

    nulls = {m.start() + 1 for m in NULL_ERROR.finditer(raw)}
    hits = [m.start() for m in SEARCH.finditer(raw) if m.start() not in nulls]
    visited = list(dict.fromkeys(round_of_offset(h) for h in hits))
    target = round_of_step(known["step_index"])
    found = target in visited
    if found:
        visited = visited[: visited.index(target) + 1]
    searched = sum(bounds[n + 1] - bounds[n] for n in visited)
    search_then_read = searched if found else searched + top_down

    return {
        "file": entry["file"],
        "heuristic": known["heuristic"],
        "step_index": known["step_index"],
        "raw_file_chars": len(raw),
        "top_to_bottom_chars": top_down,
        "search_then_read_chars": search_then_read,
        "search_finds_step": found,
        "rounds_visited_by_search": len(visited),
        "console_chars": len(finding["reason"])
        + sum(shown_in_inspector(run.steps[i]) for i in steps),
    }


def main() -> int:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    rows = [measure(r) for r in manifest["runs"] if r["planted"]]
    keys = ("top_to_bottom_chars", "search_then_read_chars", "console_chars")
    by_kind = {}
    for kind in dict.fromkeys(r["heuristic"] for r in rows):
        mine = [r for r in rows if r["heuristic"] == kind]
        by_kind[kind] = {
            "runs": len(mine),
            "search_finds_step": sum(r["search_finds_step"] for r in mine),
            **{k: round(statistics.median(r[k] for r in mine)) for k in keys},
        }
    doc = {
        "command": "uv run --project backend python study/reading_cost.py",
        "data": "tests/fixtures/runs, written by tests/fixtures/generate.py",
        "unit": "characters read until the evidence for the first bad step has been seen",
        "median_by_kind": by_kind,
        "runs": rows,
    }
    out = ROOT / "results" / "reading-cost.json"
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")

    print(f"{'kind':<16}{'runs':>5}{'top to bottom':>15}{'search, read':>14}{'console':>9}", end="")
    print("  search finds it")
    for kind, r in by_kind.items():
        print(
            f"{kind:<16}{r['runs']:>5}{r['top_to_bottom_chars']:>15}{r['search_then_read_chars']:>14}"
            f"{r['console_chars']:>9}  {r['search_finds_step']} of {r['runs']}"
        )
    print(f"wrote {out.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
