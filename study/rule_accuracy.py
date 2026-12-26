"""How often the console points at the step people marked, on public agent traces.

    uv run --project backend python study/traces.py                 # once, fetches the traces
    uv run --project backend python study/rule_accuracy.py --fit    # weights, dev traces only
    uv run --project backend python study/rule_accuracy.py          # results, both splits

Every method names one step per run or none:

- rules: ``review_console.rules``, what the console does.
- earliest hit: the same rules, but the earliest hit wins and weights are ignored.
- simple checks: ``study/simple_rules.py``, what the console did first.
- error search: the first step whose text contains an error word.
- n-th model call: always the same position. The best one on dev is the baseline
  to beat, because people often mark an early step.

``exact`` is the share of runs in which the method named the marked step (of a
span or message that became several steps, any of them). ``near`` allows one model
call more or less. Runs in which a method stays silent count as misses.

The console can also raise a false alarm. AgentRx ships tau-bench runs that
passed; the script counts how many of those get a finding.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
from bisect import bisect_right
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from typing import Any

import traces
from simple_rules import find_failures as simple_failures
from traces import DATA, DATASETS, ROOT, Labelled

from review_console import ingest
from review_console.model import Step, text_of
from review_console.rules import RULES, WEIGHTS, Hit, first_hits, rank

WEIGHTS_FILE = ROOT / "backend" / "review_console" / "rule_weights.json"
SEARCH = re.compile(r"error|exception|traceback|fail|denied|not found|timeout", re.IGNORECASE)
POSITIONS = 6
PRIOR, PRIOR_RUNS = 0.12, 4  # a rule starts at the hit rate of a random step


# ---- one row per run, small enough to pass between processes ----


def new_text(step: Step) -> str:
    """What a step adds. A model call's input repeats the conversation, so it is left out."""
    parts = [step.output, step.error if step.error != step.output else None]
    if step.kind == "tool_call":
        parts.insert(0, step.input)
    return " ".join(text_of(p) for p in parts if p)


def record_offsets(t: Labelled) -> list[int]:
    """Where each step's record starts in the raw file."""
    out, at = [], 0
    for s in t.run.steps:
        span = s.attributes.get("span_id")
        if span:
            found = t.raw.find(f'"span_id": "{span}"')
        else:
            text = text_of(s.output) or text_of(s.input)
            found = t.raw.find(json.dumps(text[:60], ensure_ascii=False)[1:-1], at)
        at = max(at, found)
        out.append(at)
    return out


def reading(t: Labelled, order: list[int]) -> dict[str, int]:
    """Characters read until the marked step has been read, four ways."""
    sizes = [len(new_text(s)) for s in t.run.steps]
    target = min(t.first)
    starts = record_offsets(t)
    ends = [max(b, a) for a, b in zip(starts, [*starts[1:], len(t.raw)], strict=True)]
    hits = [m.start() for m in SEARCH.finditer(t.raw)]
    visited = list(dict.fromkeys(max(0, bisect_right(starts, h) - 1) for h in hits))
    if target in visited:
        seen = visited[: visited.index(target) + 1]
        searched = sum(ends[i] - starts[i] for i in seen)
    else:
        searched = sum(ends[i] - starts[i] for i in visited) + ends[target]
    if any(i in t.first for i in order):
        stop = next(n for n, i in enumerate(order) if i in t.first)
        jumped = sum(sizes[i] for i in order[: stop + 1])
    else:
        rest = [i for i in range(target + 1) if i not in order]
        jumped = sum(sizes[i] for i in order) + sum(sizes[i] for i in rest)
    return {
        "raw_top_to_bottom": ends[target],
        "raw_search_then_read": searched,
        "steps_in_order": sum(sizes[: target + 1]),
        "suggestions_then_steps": jumped,
    }


def rows_of(dataset: str) -> list[dict[str, Any]]:
    rows = []
    for t in traces.load_all((dataset,)):
        trace, hits = first_hits(t.run)
        ranked = [i for i, _ in rank(trace, hits, WEIGHTS)]
        simple = simple_failures(t.run)["earliest"]
        rows.append(
            {
                "dataset": dataset,
                "id": t.id,
                "split": t.split,
                "steps": len(t.run.steps),
                "first": sorted(t.first),
                "first_any": sorted(t.first_any),
                "models": [s.index for s in trace.models],
                "author": [trace.author(s) for s in t.run.steps],
                "hits": {n: [h.step_index, h.evidence_index] for n, h in hits.items()},
                "simple": simple and simple["step_index"],
                "search": next((s.index for s in t.run.steps if SEARCH.search(new_text(s))), None),
                "reading": reading(t, ranked) if t.first else None,
            }
        )
    return rows


def passing_rows() -> list[dict[str, Any]]:
    path = DATA / "agentrx" / "data" / "tau_retail" / "tau_dataset_full.json"
    rows = []
    for row in json.loads(path.read_text("utf-8")):
        if row["reward"] != 1:
            continue
        run = ingest.load(json.dumps({"messages": row["traj"]}))
        trace, hits = first_hits(run)
        rows.append(
            {
                "id": row["task_id"],
                "models": [s.index for s in trace.models],
                "hits": {n: [h.step_index, h.evidence_index] for n, h in hits.items()},
                "simple": bool(simple_failures(run)["earliest"]),
            }
        )
    return rows


# ---- methods ----


class _Models:
    """The one thing ``rank`` needs from a trace."""

    def __init__(self, indices: list[int]) -> None:
        self.models = [Step(i, "model_call", "", 0, 0) for i in indices]


def ranked(row: dict[str, Any], weights: dict[str, float], without: str = "") -> list[int]:
    hits = {n: Hit(n, i, e, "") for n, (i, e) in row["hits"].items() if n != without}
    return [i for i, _ in rank(_Models(row["models"]), hits, weights)]


def top(row: dict[str, Any], weights: dict[str, float], without: str = "") -> int | None:
    return next(iter(ranked(row, weights, without)), None)


def position(row: dict[str, Any], n: int) -> int | None:
    return row["models"][min(n, len(row["models"]) - 1)] if row["models"] else None


def fit(rows: list[dict[str, Any]]) -> dict[str, float]:
    fired, right = Counter(), Counter()
    for r in rows:
        for name, (step, _) in r["hits"].items():
            fired[name] += 1
            right[name] += step in r["first"]
    return {n: round((right[n] + PRIOR * PRIOR_RUNS) / (fired[n] + PRIOR_RUNS), 3) for n in RULES}


# ---- scores ----


def outcome(row: dict[str, Any], step: int | None, target: str) -> tuple[bool, bool]:
    if step is None:
        return False, False
    turn = {m: n for n, m in enumerate(row["models"])}

    def turn_of(i: int) -> int:
        return turn.get(row["author"][i], 0)

    near = min(abs(turn_of(step) - turn_of(i)) for i in row[target]) <= 1
    return step in row[target], near


def score(rows: list[dict[str, Any]], method, target: str = "first") -> dict[str, Any]:
    rows = [r for r in rows if r[target]]
    steps = [method(r) for r in rows]
    outcomes = [outcome(r, s, target) for r, s in zip(rows, steps, strict=True)]
    n = max(1, len(rows))
    return {
        "runs": len(rows),
        "named": round(sum(s is not None for s in steps) / n, 3),
        "exact": round(sum(e for e, _ in outcomes) / n, 3),
        "near": round(sum(x for _, x in outcomes) / n, 3),
    }


def interval(rows: list[dict[str, Any]], a, b, which: int) -> list[float]:
    """95% bootstrap interval for the difference between two methods on the same runs."""
    rows = [r for r in rows if r["first"]]
    d = [outcome(r, a(r), "first")[which] - outcome(r, b(r), "first")[which] for r in rows]
    rng = random.Random(0)
    means = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(4000))
    return [round(means[100], 3), round(means[3899], 3)]


def report(rows: list[dict[str, Any]], best: int) -> dict[str, Any]:
    def rules(r):
        return top(r, WEIGHTS)

    def fixed(r):
        return position(r, best)

    def simple(r):
        return r["simple"]

    methods = {
        "rules": rules,
        "earliest hit": lambda r: min((s for s, _ in r["hits"].values()), default=None),
        "simple checks": simple,
        "error search": lambda r: r["search"],
        **{f"model call {n + 1}": (lambda r, n=n: position(r, n)) for n in range(POSITIONS)},
    }
    lengths = {"up to 8": (0, 8), "9 to 20": (9, 20), "over 20": (21, 10**9)}
    everything = score(rows, rules)
    marked = [r for r in rows if r["first"]]
    out = {
        "methods": {n: score(rows, m) for n, m in methods.items()},
        "any_impact": {
            n: score(rows, methods[n], "first_any")
            for n in ("rules", "simple checks", *(f"model call {k + 1}" for k in range(3)))
        },
        "difference": {
            f"rules minus {name}": {
                "exact_95": interval(rows, rules, other, 0),
                "near_95": interval(rows, rules, other, 1),
            }
            for name, other in (("fixed position", fixed), ("simple checks", simple))
        },
        "marked_step_in_first_three_suggestions": round(
            sum(bool(set(ranked(r, WEIGHTS)[:3]) & set(r["first"])) for r in marked) / len(marked),
            3,
        ),
        "by_dataset": {},
        "by_length": {},
        "each_rule": {},
        "reading_median_chars": {
            k: round(statistics.median(r["reading"][k] for r in marked))
            for k in marked[0]["reading"]
        },
    }
    shown = {"rules": rules, "fixed position": fixed, "simple checks": simple}
    for d in DATASETS:
        mine = [r for r in rows if r["dataset"] == d]
        out["by_dataset"][d] = {n: score(mine, m) for n, m in shown.items()}
    for name, (lo, hi) in lengths.items():
        mine = [r for r in rows if lo <= r["steps"] <= hi]
        out["by_length"][name] = {n: score(mine, m) for n, m in shown.items()}
    for name in RULES:
        fired = [r for r in marked if name in r["hits"]]
        right = sum(r["hits"][name][0] in r["first"] for r in fired)
        without = score(rows, lambda r, name=name: top(r, WEIGHTS, name))
        out["each_rule"][name] = {
            "runs": len(fired),
            "right": right,
            "exact_lost_without_it": round(everything["exact"] - without["exact"], 3),
        }
    return out


def show(split: str, r: dict[str, Any]) -> None:
    print(f"\n== {split}\n{'method':<18}{'runs':>5}{'named':>8}{'exact':>8}{'near':>8}")
    for n, s in r["methods"].items():
        print(f"{n:<18}{s['runs']:>5}{s['named']:>8.1%}{s['exact']:>8.1%}{s['near']:>8.1%}")
    print("any impact:", {n: s["exact"] for n, s in r["any_impact"].items()})
    print("difference:", r["difference"])
    print("in first three suggestions:", r["marked_step_in_first_three_suggestions"])
    for part in ("by_dataset", "by_length"):
        for k, v in r[part].items():
            cells = "  ".join(f"{n} {s['exact']:.1%} / {s['near']:.1%}" for n, s in v.items())
            print(f"{k:<14}{v['rules']['runs']:>4}  {cells}")
    for n, v in r["each_rule"].items():
        print(f"{n:<24}{v['right']:>4} of {v['runs']:<4} lost {v['exact_lost_without_it']:+.1%}")
    print("reading:", r["reading_median_chars"])


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--fit", action="store_true", help="write the weights from dev traces")
    p.add_argument("--dev", action="store_true", help="score dev traces only, write nothing")
    args = p.parse_args()

    traces.fetch()
    with ProcessPoolExecutor(max_workers=3) as pool:
        passing = pool.submit(passing_rows)
        rows = [r for part in pool.map(rows_of, DATASETS) for r in part]
        passed = passing.result()
    dev = [r for r in rows if r["split"] == "dev"]
    if args.fit:
        weights = fit([r for r in dev if r["first"]])
        doc = {"command": "study/rule_accuracy.py --fit", "runs": "dev", "weights": weights}
        WEIGHTS_FILE.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(weights, indent=1))
        return 0

    exact = [score(dev, lambda r, n=n: position(r, n))["exact"] for n in range(POSITIONS)]
    best = exact.index(max(exact))
    if args.dev:
        show("dev", report(dev, best))
        return 0
    held = [r for r in rows if r["split"] == "heldout"]
    alarms = Counter(top(r, WEIGHTS) is not None for r in passed)
    strong = sum(any(WEIGHTS[n] >= 0.2 for n in r["hits"]) for r in passed)
    doc = {
        "command": "uv run --project backend python study/rule_accuracy.py",
        "sources": {n: {"repo": r, "commit": c} for n, (r, c, _) in traces.SOURCES.items()},
        "fixed_position": f"model call {best + 1}, the best on dev",
        "heldout": report(held, best),
        "dev": report(dev, best),
        "passing_runs": {
            "runs": len(passed),
            "rules_with_a_finding": alarms[True],
            "rules_with_a_finding_of_weight_0.2_or_more": strong,
            "simple_checks_with_a_finding": sum(r["simple"] for r in passed),
            "by_rule": dict(Counter(n for r in passed for n in r["hits"])),
        },
        "rows": [{k: v for k, v in r.items() if k not in ("models", "author")} for r in rows],
    }
    out = ROOT / "results" / "rule-accuracy.json"
    text = json.dumps(doc, indent=1)
    head, _, _ = text.partition('\n "rows": [')
    body = ",\n".join("  " + json.dumps(r) for r in doc["rows"])
    out.write_text(f'{head}\n "rows": [\n{body}\n ]\n}}\n', encoding="utf-8", newline="\n")
    show("heldout", doc["heldout"])
    show("dev", doc["dev"])
    print("\npassing runs:", doc["passing_runs"])
    print(f"wrote {out.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
