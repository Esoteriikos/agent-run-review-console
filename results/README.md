# Results

| File | Command |
|---|---|
| `reading-cost.json` | `uv run --project backend python study/reading_cost.py` |
| `timed-session-A.json`, `timed-session-B.json` | `uv run --project backend python study/timed_session.py --reader A` (then `B`), with the console running |

`reading-cost.json` counts the characters read before the evidence for the first
bad step has been seen. It counts text, not seconds, so it is the same on every
machine.

The runs come from `tests/fixtures/generate.py`, which places one known bad step
in each run and stops if the heuristics do not find it. The counts therefore say
how much reading the console saves once a heuristic is right. They say nothing
about how often the heuristics are right on other traces.
