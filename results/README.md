# Results

| File | Command |
|---|---|
| `reading-cost.json` | `uv run --project backend python study/reading_cost.py` |
| `rule-accuracy.json` | `uv run --project backend python study/rule_accuracy.py`, after `study/traces.py` has fetched the traces |
| `long-runs.json` | the `measure` workflow, which runs `uv run --project backend python study/load.py --page` for this version and for the one before it |
| `timed-session-A.json`, `timed-session-B.json` | `uv run --project backend python study/timed_session.py --reader A` (then `B`), with the console running |

`reading-cost.json` counts the characters read before the evidence for the first
bad step has been seen. It counts text, not seconds, so it is the same on every
machine.

The runs come from `tests/fixtures/generate.py`, which places one known bad step
in each run and stops if the rules do not find it. The counts therefore say
how much reading the console saves once a rule is right. They say nothing
about how often the rules are right on other traces. That is what
`rule-accuracy.json` measures, on public traces that people annotated. It holds
one row per run: the steps people marked and the steps each rule named.
