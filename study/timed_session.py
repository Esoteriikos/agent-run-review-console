"""Time a person finding the first bad step, half the runs raw and half in the console.

Start the console, then in a second terminal:

    uv run --project backend python study/timed_session.py --reader A

Runs come in random order under neutral names. For each one the script opens
the raw file or the console page, starts the clock, and stops it when you type
the step. Answer with the step number (console) or with any timestamp of the
step copied from the file (raw). Reader A and reader B get opposite halves, so
two readers cover every run both ways. Writes results/timed-session-<reader>.json.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import tempfile
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "backend"))

from review_console import ingest  # noqa: E402
from review_console.model import Run, parse_time_ms  # noqa: E402
from review_console.rules import find_failures  # noqa: E402


def steps_meant(answer: str, run: Run) -> set[int]:
    """Step indices an answer can refer to: a step number, or a start or end timestamp."""
    answer = answer.strip().strip('",')
    if answer.isdigit() and int(answer) < len(run.steps):
        return {int(answer)}
    try:
        t = parse_time_ms(answer)
    except ValueError:
        return set()
    return {s.index for s in run.steps if t in (s.started_at, s.ended_at)}


def accepted(run: Run, known: int) -> set[int]:
    """The known step, or the model call that caused it when the run shows one."""
    jump = find_failures(run)["jump"]
    pair = {jump["step_index"], jump["evidence_index"]} if jump else set()
    return pair if known in pair else {known}


def upload(url: str, raw: str, name: str) -> str:
    req = urllib.request.Request(f"{url}/api/runs?name={name}", data=raw.encode(), method="POST")
    with urllib.request.urlopen(req) as res:
        return json.load(res)["id"]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--reader", choices=["A", "B"], required=True)
    p.add_argument("--url", default="http://127.0.0.1:8000")
    args = p.parse_args()

    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    entries = [r for r in manifest["runs"] if r["planted"]]
    trials = [
        (r, "console" if (n % 2 == 0) == (args.reader == "A") else "raw")
        for n, r in enumerate(entries)
    ]
    random.shuffle(trials)

    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for n, (entry, how) in enumerate(trials, 1):
            source = FIXTURES / "runs" / entry["file"]
            # Some files carry their own name, which says what kind of failure they hold.
            raw = source.read_text(encoding="utf-8").replace(source.stem, f"run-{n}")
            run = ingest.load(raw)
            print(f"\n[{n}/{len(trials)}] {how}. Task: {run.task}")
            input("Press Enter to open it and start the clock. ")
            if how == "console":
                webbrowser.open(f"{args.url}/#/runs/{upload(args.url, raw, f'run-{n}')}")
            else:
                copy = Path(tmp) / f"run-{n}{source.suffix}"
                copy.write_text(raw, encoding="utf-8")
                webbrowser.open(copy.as_uri())
            start = time.perf_counter()
            while not (meant := steps_meant(input("First bad step: "), run)):
                print("Not a step number or a timestamp in this run.")
            seconds = time.perf_counter() - start
            results.append(
                {
                    "file": entry["file"],
                    "heuristic": entry["planted"]["heuristic"],
                    "how": how,
                    "seconds": round(seconds, 1),
                    "correct": bool(accepted(run, entry["planted"]["step_index"]) & meant),
                }
            )

    out = ROOT / "results" / f"timed-session-{args.reader}.json"
    out.write_text(
        json.dumps({"reader": args.reader, "trials": results}, indent=1) + "\n", encoding="utf-8"
    )
    print()
    for how in ("raw", "console"):
        mine = [r for r in results if r["how"] == how]
        right = sum(r["correct"] for r in mine)
        median = statistics.median(r["seconds"] for r in mine)
        print(f"{how:<8} median {median:.0f} s, {right} of {len(mine)} right")
    print(f"wrote {out.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
