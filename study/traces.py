"""Public agent traces in which people marked the step that went wrong.

    uv run --project backend python study/traces.py

fetches three datasets at fixed commits into ``data/`` (about 200 MB, ignored by
git) and prints what they hold. The traces are not part of this repository.

- **TRAIL** (Patronus AI, MIT): OpenTelemetry traces of smolagents on GAIA and
  SWE-bench. Annotators marked every error by span.
- **Who&When** (Zhang et al., ICML 2025, MIT): failed multi-agent chats. One
  message is marked as the decisive mistake.
- **AgentRx** (Microsoft, MIT): failed tau-bench retail conversations. Every
  failure is marked, and one of them as the root cause.

Traces are split into ``dev`` and ``heldout`` by a hash of the task text, so two
runs of one task are on the same side. Rules were designed on ``dev`` only, and
every trace that was opened while building the loaders was moved there.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "backend"))

from review_console import ingest  # noqa: E402
from review_console.model import Run  # noqa: E402

SOURCES = {
    "trail": (
        "patronus-ai/trail-benchmark",
        "0ffbed9db859b4a66250dc783fa4dccf86869595",
        ["/benchmarking/data/", "/benchmarking/processed_annotations_*/"],
    ),
    "whowhen": (
        "ag2ai/Agents_Failure_Attribution",
        "1bcbbd96ba563400cededae6189833b8ea59dcae",
        ["/Who&When/"],
    ),
    "agentrx": (
        "microsoft/AgentRx",
        "7a18c79708e7671be15124460f4f7296107c2a55",
        ["/data/tau_retail/", "/data/ground_truth/"],
    ),
}
DATASETS = ("trail-gaia", "trail-swe", "whowhen-auto", "whowhen-hand", "agentrx-tau")

# Opened while checking that labels and steps line up, so they cannot be held out.
OPENED = {
    "trail-gaia": {"3215fc75e81bdb73706a4fb37b66427f", "5e5dc94e090341c564d582f551a0cddb"},
    "trail-swe": {"72822db6e120878d916b515c2501246b"},
    "whowhen-auto": {"1"},
    "whowhen-hand": {"10"},
    "agentrx-tau": {"2", "3", "4", "12", "20", "21", "28", "31", "32", "34", "38", "39"},
}


@dataclass
class Labelled:
    """A run and the steps people marked.

    ``first`` is the step a reviewer should be sent to. TRAIL grades each error,
    and a missing end tag graded LOW is not where a run went wrong, so there it is
    the first error graded MEDIUM or HIGH. ``first_any`` ignores the grade.
    """

    dataset: str
    id: str
    run: Run
    first: frozenset[int]
    first_any: frozenset[int]
    marked: frozenset[int]
    raw: str

    @property
    def split(self) -> str:
        if self.id in OPENED[self.dataset]:
            return "dev"
        key = " ".join(self.run.task.lower().split()) or self.id
        return "dev" if hashlib.sha256(key.encode()).digest()[0] % 2 == 0 else "heldout"


def fetch() -> None:
    for name, (repo, commit, paths) in SOURCES.items():
        target = DATA / name
        if target.is_dir() and _git(target, "rev-parse", "HEAD") == commit:
            continue
        print(f"fetching {repo} at {commit[:12]}")
        target.mkdir(parents=True, exist_ok=True)
        _git(target, "init", "-q")
        _git(target, "config", "core.longpaths", "true")
        _git(target, "sparse-checkout", "set", "--no-cone", *paths)
        url = f"https://github.com/{repo}"
        _git(target, "fetch", "-q", "--depth", "1", "--filter=blob:none", url, commit)
        _git(target, "remote", "add", "origin", url)
        _git(target, "config", "remote.origin.promisor", "true")
        _git(target, "checkout", "-q", commit)


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode and args[0] not in ("rev-parse", "remote"):
        raise RuntimeError(f"git {args[0]} failed in {cwd}: {done.stderr.strip()}")
    return done.stdout.strip()


def _lenient(text: str) -> dict:
    """One TRAIL annotation file has a trailing comma, see docs/upstream.md."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(re.sub(r",(\s*[\]}])", r"\1", text))


def _steps_where(run: Run, key: str, values: set) -> set[int]:
    return {s.index for s in run.steps if s.attributes.get(key) in values}


def _trail(split_dir: str, notes_dir: str, dataset: str) -> Iterator[Labelled]:
    base = DATA / "trail" / "benchmarking"
    for path in sorted((base / "data" / split_dir).glob("*.json")):
        raw = path.read_text(encoding="utf-8")
        notes = _lenient((base / notes_dir / path.name).read_text(encoding="utf-8"))
        run = ingest.load(raw, name=path.stem)
        errors = notes.get("errors", [])
        graded = [e for e in errors if str(e.get("impact")).upper() in ("MEDIUM", "HIGH")]
        marked = _steps_where(run, "span_id", {e.get("location") for e in errors})
        firsts = []
        for chosen in (graded, errors):
            at = _steps_where(run, "span_id", {e.get("location") for e in chosen})
            span = run.steps[min(at)].attributes["span_id"] if at else None
            firsts.append(frozenset(_steps_where(run, "span_id", {span}) if at else ()))
        yield Labelled(dataset, path.stem, run, *firsts, frozenset(marked), raw)


def _whowhen(folder: str, dataset: str) -> Iterator[Labelled]:
    for path in sorted((DATA / "whowhen" / "Who&When" / folder).glob("*.json")):
        raw = path.read_text(encoding="utf-8")
        doc = json.loads(raw)
        run = ingest.load(raw, name=path.stem)
        first = frozenset(_steps_where(run, "message_index", {int(doc["mistake_step"])}))
        yield Labelled(dataset, path.stem, run, first, first, first, raw)


def _agentrx() -> Iterator[Labelled]:
    base = DATA / "agentrx" / "data"
    notes = json.loads((base / "ground_truth" / "tau_ground_truth.json").read_text("utf-8"))
    by_id = {n["trajectory_id"]: n for n in notes}
    for row in json.loads((base / "tau_retail" / "tau_dataset_failed.json").read_text("utf-8")):
        note = by_id[row["task_id"]]
        raw = json.dumps({"messages": row["traj"]}, indent=1, ensure_ascii=False)
        run = ingest.load(raw, name=f"tau-{row['task_id']}")
        # Annotators count messages from 1.
        at = {f["failure_id"]: f["step_number"] - 1 for f in note["failures"]}
        root = _steps_where(run, "message_index", {at[note["root_cause"]["failure_id"]]})
        marked = _steps_where(run, "message_index", set(at.values()))
        first = frozenset(root)
        yield Labelled(
            "agentrx-tau", str(row["task_id"]), run, first, first, frozenset(marked), raw
        )


def load_all(datasets: tuple[str, ...] = DATASETS) -> Iterator[Labelled]:
    if "trail-gaia" in datasets:
        yield from _trail("GAIA", "processed_annotations_gaia", "trail-gaia")
    if "trail-swe" in datasets:
        yield from _trail("SWE Bench", "processed_annotations_swe_bench", "trail-swe")
    if "whowhen-auto" in datasets:
        yield from _whowhen("Algorithm-Generated", "whowhen-auto")
    if "whowhen-hand" in datasets:
        yield from _whowhen("Hand-Crafted", "whowhen-hand")
    if "agentrx-tau" in datasets:
        yield from _agentrx()


def main() -> int:
    fetch()
    rows: Counter = Counter()
    for t in load_all():
        rows[t.dataset, "traces"] += 1
        rows[t.dataset, "steps"] += len(t.run.steps)
        rows[t.dataset, t.split] += 1
        rows[t.dataset, "no label"] += not t.first
    print(f"{'dataset':<14}{'traces':>8}{'steps':>8}{'dev':>6}{'heldout':>9}{'no label':>10}")
    for d in DATASETS:
        n = [rows[d, k] for k in ("traces", "steps", "dev", "heldout", "no label")]
        print(f"{d:<14}{n[0]:>8}{n[1]:>8}{n[2]:>6}{n[3]:>9}{n[4]:>10}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
