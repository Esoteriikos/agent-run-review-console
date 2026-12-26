"""Write runs of any length, to see how the console copes with tens of thousands of steps.

    uv run --project backend python study/long_runs.py 50000

Each round is a model call, a tool call and its result, about 1.5 KB of text. One
tool call fails four fifths of the way through. ``--seed`` changes the text, and
``--vary`` replaces that share of the rounds, so two runs can be compared.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = "Rename the settings module to config across the repository and keep the tests passing."
WORDS = """config settings module import rename test package loader value option parser cache
schema request handler session token client server route model field index query table""".split()
TOOLS = ("read_file", "edit_file", "search", "run_tests")


def text(rng: random.Random, words: int) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(words))


def lines(steps: int, seed: int = 0, vary: float = 0.0, name: str = "long") -> list[str]:
    changed = random.Random(f"vary-{seed}")
    out = [json.dumps({"run": {"id": f"{name}-{steps}-{seed}", "name": name, "task": TASK}})]
    at = 1_790_000_000_000
    fail_at = steps * 4 // 5 // 3
    for n in range(steps // 3):
        rng = random.Random(f"{seed if changed.random() < vary else 0}-{n}")
        tool = rng.choice(TOOLS)
        path = f"src/{rng.choice(WORDS)}/{rng.choice(WORDS)}_{n}.py"
        common = {"started_at": at, "ended_at": at + 900}
        out.append(
            json.dumps(
                {
                    "kind": "model_call",
                    "name": "model",
                    **common,
                    "input": {"turn": n},
                    "output": f"Next I look at {path} for the config settings. {text(rng, 60)}",
                    "tokens_in": 1000 + n % 500,
                    "tokens_out": 80,
                }
            )
        )
        call = {"kind": "tool_call", "name": tool, "started_at": at + 900, "ended_at": at + 950}
        out.append(json.dumps({**call, "input": {"path": path, "note": text(rng, 5)}}))
        result = {"kind": "tool_result", "name": tool, "started_at": at + 950, "ended_at": at + 950}
        if n == fail_at:
            result |= {"status": "error", "error": f"FileNotFoundError: {path}"}
        else:
            result["output"] = text(rng, 120)
        out.append(json.dumps(result))
        at += 1000
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("steps", type=int)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--vary", type=float, default=0.0)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    out = args.out or ROOT / "data" / f"long-{args.steps}-{args.seed}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join(lines(args.steps, args.seed, args.vary, out.stem)) + "\n"
    out.write_text(body, encoding="utf-8", newline="\n")
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
