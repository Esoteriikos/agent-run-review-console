# Finding the step where an agent run went wrong

## The question

How fast can a person find the step where an agent run went wrong?

A run is a sequence of model calls, tool calls and results, often hundreds of
steps long. When it ends badly, someone opens the log, searches for "error" and
scrolls. This project asks how much of that a set of plain rules can take over,
and measures it against people who marked the bad step by hand.

## The design

The hard part is naming the step to blame without reading everything. The error in the log is rarely it. The four simple checks stopped at the first failed result, and people almost never mark that step: they mark the model call that caused it, a step or more earlier.

So each rule returns two steps, the one to blame and the one where it shows. With spans, the parent span decides who asked for a failed action, because a nested agent may have run in between. Without spans it is the model call before.

A rule's weight is how often its first hit was the marked step on the first 176 runs. Steps named by several rules add up, and later steps count a little less, because the question is where the run went wrong first. This weighting adds little: taking the earliest hit of the same rules scores 30.4%. It stays because it also puts the other findings in order.

Choices made:

- **Rules instead of a model as judge.** Each finding states its reason and is the same every time, with no key and no cost per run. The price is that the rules see words, not meaning.
- **The target was fixed before the last 161 runs were scored,** and so were the rules. The commits of [pull request 12](https://github.com/Esoteriikos/agent-run-review-console/pull/12/commits) show the order: rules first, results next.
- **Rules that did not help were dropped:** a missing end tag, a planner that reports a stall, an instruction given twice, output printed one character per line. Loops, ignored results and drift stay although they rarely match a mark, because they explain a run even when they are not its first mistake. Their low weight puts them last.
- **Traces I had looked at count as seen.** The two groups are split by a hash of the task text, which keeps runs of the same task together. Every trace opened while the readers for these formats were written was then moved to the 176, whatever its hash. That leaves only 3 of the AgentRx runs among the 161, and one run whose task also occurs in the 176. The console names the wrong step on that one.
- **Steps align on kind and tool name, then compare content.** Aligning on content would pair almost nothing, because model text differs on every run.

### Long runs

The first version stored a run as one JSON document, sent all of it to the page, drew every row and aligned two runs with `difflib` on the whole length. That is comfortable up to a few thousand steps.

- **One row per step in SQLite.** The findings are worked out once, at upload, and stored with a fingerprint of the rules. When the rules change, a run gets new findings the next time it is read.
- **The page gets an outline.** Kind, name, times, status and tokens of every step, without the content. A step's content is fetched when it is selected. Sending the outline in pages was rejected: the timeline needs every step anyway.
- **Only rows in view are drawn,** above 500 rows. Shorter lists are drawn whole, so the browser's own search still finds every row. Above 1,000 steps, timeline bars that start in the same pixel become one, and a click on it goes to the first error in it.
- **The comparison is cut at anchors,** as in a patience diff: steps whose content occurs exactly once in each run, in the same order. `difflib` then aligns the gaps. A window alone was tried first and rejected: with 300 steps missing from one side and a window of 400, the two sides never lined up again, and similarity fell from 90% to 56%.
- **Limits: 100 MB and 200,000 steps.** An upload is read whole into memory. Streaming the parse was rejected, because six of the seven formats are one JSON document, and spans may come in any order.

### Malformed traces

A test takes one small trace per format, puts each of 13 wrong values in every place, removes every field once, and expects a readable run or a message that says what is wrong. Files cut off at any point, deep nesting, invalid UTF-8 and binary data are tested as well. It found four faults: `metadata` of the wrong type ended in a server error, runs with an empty id or a slash in the id could not be opened, and a JSONL file with one line was refused.

## Results

### Does it point at the right step?

Measured on public traces of failed agent runs in which people marked the step that went wrong. The rules and their weights were set on 176 of them. These are the other 161, scored once afterwards.

| Method | Names the marked step | Within one model call |
|---|---|---|
| **This console** | **31.7%** | **53.4%** |
| Always the third model call, the best fixed position on the first 176 | 20.5% | 51.6% |
| First step that contains an error word | 5.0% | 34.8% |
| The four simple checks this console started with | 0.6% | 28.0% |

```
uv run --project backend python study/traces.py          # fetches the traces, about 200 MB
uv run --project backend python study/rule_accuracy.py
```

Against the fixed position, the lead in the first column is 4 to 19 points (95% bootstrap interval). In the second column it is -6 to +9 points, so no difference is shown there.

| Traces | Runs | This console | Third model call | Simple checks |
|---|---|---|---|---|
| TRAIL, GAIA questions | 55 | 47.3% | 36.4% | 0.0% |
| TRAIL, SWE-bench fixes | 15 | 6.7% | 6.7% | 0.0% |
| Who&When, generated agent teams | 63 | 33.3% | 19.0% | 1.6% |
| Who&When, Magentic-One | 25 | 12.0% | 0.0% | 0.0% |
| AgentRx, tau-bench retail | 3 | 0 of 3 | 0 of 3 | 0 of 3 |
| All, up to 8 steps | 36 | 58.3% | 47.2% | 0.0% |
| All, 9 to 20 steps | 70 | 30.0% | 21.4% | 1.4% |
| All, over 20 steps | 55 | 16.4% | 1.8% | 0.0% |

What each rule adds, on the same 161 runs:

| Rule | Right, of the runs where it fired | Lost without it |
|---|---|---|
| A run with tools never used one | 24 of 39 | 8.7 points |
| A step failed: blame the model call that asked for it | 21 of 77 | 3.1 points |
| A page shares few words with the request | 2 of 20 | 1.3 points |
| A tool came back empty | 4 of 9 | 0.6 points |
| Values were made up ("assume", "hypothetical") | 14 of 43 | 0.0 points |
| The text names a tool, the code never calls it | 11 of 27 | 0.0 points |
| An argument the tool does not declare | 4 of 13 | 0.0 points |
| A failed result was ignored | 2 of 14 | 0.0 points |
| The same call in a loop | 1 of 15 | 0.0 points |
| Drift from the task | 0 of 16 | 0.0 points |
| The next step says the last one did not work | 17 of 71 | -0.6 points |

Where it loses:

- **It is wrong more often than right.** Treat the jump as the first place to look. The marked step is among the first three findings in 40.4% of runs.
- **Runs that passed also get findings:** 31 of 73 passing tau-bench runs, against 26 for the simple checks.
- **Small slips are missed.** TRAIL grades each error, and the tables count the first one graded medium or high. Counting every slip, such as a missing end tag, always naming the second model call scores 33.7% and this console 24.7%.

The traces are [TRAIL](https://github.com/patronus-ai/trail-benchmark), [Who&When](https://github.com/ag2ai/Agents_Failure_Attribution) and [AgentRx](https://github.com/microsoft/AgentRx), at the commits fixed in [`study/traces.py`](../study/traces.py). They are fetched, not copied here. Every run's outcome is in [`results/rule-accuracy.json`](../results/rule-accuracy.json). The counts do not depend on hardware.

### How much reading does it save?

Characters read until the marked step has been read, median of the same 161 runs:

| Reader | Characters |
|---|---|
| Raw file, search for error words, then read | 30,859 |
| Raw file, top to bottom | 28,602 |
| Console, steps in order | 6,339 |
| Console, findings first, then steps in order | 3,914 |

Most of the saving comes from showing each step without the conversation it repeats. The findings save a further 38%.

On the ten sample runs, where the bad step is known because [`tests/fixtures/generate.py`](../tests/fixtures/generate.py) put it there and the rules always find it:

| First failure | Runs | Raw file, top to bottom | Raw file, search, then read | Console |
|---|---|---|---|---|
| Error | 3 | 12,758 | 1,819 | 346 |
| Ignored tool result | 2 | 18,634 | 1,778 | 408 |
| Retry loop | 2 | 12,255 | 12,255 | 444 |
| Drift from the task | 2 | 12,321 | 12,321 | 494 |

```
uv run --project backend python study/reading_cost.py
```

Seconds for a person to find the step are measured by the session described in
[`timed-session.md`](timed-session.md). It needs two readers and has not been held.

### How does it cope with long runs?

The runs come from [`study/long_runs.py`](../study/long_runs.py): rounds of a model call, a tool call and a result, about 0.6 KB a step, with one failed call four fifths of the way through. Three are stored; the second and third differ from the first in a tenth of the rounds. "Before" is commit `af6089a`. It was not run at 100,000 steps, and its comparison was not run above 10,000.

| | 1,000 steps | 10,000 steps | 50,000 steps | 100,000 steps |
|---|---|---|---|---|
| Upload, before | 39 ms | 382 ms | 3.8 s |  |
| Upload, now | 43 ms | 414 ms | 2.1 s | 4.2 s |
| List of runs, before | 70 ms | 799 ms | 9.4 s |  |
| List of runs, now | 1 ms | 1 ms | 1 ms | 1 ms |
| Open in the browser, before | 197 ms | 1.6 s | 11.7 s |  |
| Open in the browser, now | 95 ms | 133 ms | 320 ms | 545 ms |
| Jump, before | 49 ms | 298 ms | 1.4 s |  |
| Jump, now | 64 ms | 82 ms | 65 ms | 82 ms |
| Open a comparison, before | 362 ms | 6.5 s |  |  |
| Open a comparison, now | 99 ms | 199 ms | 735 ms | 1.5 s |
| Server memory at its peak, before | 67 MB | 140 MB | 437 MB |  |
| Server memory at its peak, now | 68 MB | 101 MB | 271 MB | 429 MB |
| Page heap, before | 13 MB | 98 MB | 454 MB |  |
| Page heap, now | 6 MB | 11 MB | 14 MB | 17 MB |

```
uv run --project backend python study/load.py --page --out long-runs.json
```

Measured on Intel(R) Xeon(R) 6975P-C, 4 cores, Linux 7.0.0, Python 3.14.4, Chromium 161.0.8219.4, a GitHub Actions runner. Times are medians of three uploads, five requests and one page load, so the page times are the least steady.

- **Short runs gain little.** Up to 10,000 steps an upload takes slightly longer than before, because each step is now a row and gets a digest. In a run of 1,000 steps the jump takes longer too, because the step is fetched.
- The outline is 16.6 MB at 100,000 steps. On the same machine that is quick; over a slow network it would not be.

## Where it stops

- A mistake that leaves no trace in the wording is not found: wrong arithmetic, a misread table, a policy the agent broke politely.
- The rules compare words, and the word lists are English. A model that paraphrases the task can be reported as drifting.
- The accuracy figures come from failed runs. On a run that passed, a finding is a false alarm.
- The SWE-bench annotators often mark the call that reads a failure, one after the call that caused it. The rules name the cause.
- File diffs come from the arguments of edit and write calls, so they show the replaced text, not the whole file.
- Transcripts without timestamps get evenly spaced ones, so their durations mean nothing.
- There is no login. The container listens on the local machine only.
- Two long runs with no step in common have no anchors. They are aligned a window of 1,000 steps at a time, which is less exact than one pass over the whole length.
- The list of runs has no pages. It is one row per run, but thousands of runs make a long page.

