# agent-run-review-console

A web console for agent traces that answers one question: at which step did this run go wrong?

![A run open at the tool result the model ignored](docs/run.png)

## Quickstart

```
docker compose up --build
```

Open <http://127.0.0.1:8000>. The console starts with ten sample runs. Open one and press **Jump to likely failure**.

Without Docker, with [uv](https://docs.astral.sh/uv/) and Node 22:

```
./run.sh        # Linux, macOS
./run.ps1       # Windows
```

To review your own run, use **Upload a run** on the first page, or:

```
curl --data-binary @trace.json "http://127.0.0.1:8000/api/runs?name=my-run"
```

To check a file without starting the server:

```
uv run --project backend review-console inspect trace.json
```

### Accepted formats

The format is detected from the content.

| Format | What it is |
|---|---|
| `otel` | OpenTelemetry spans with `gen_ai.*` attributes, as a span list or an OTLP JSON export |
| `otel` | OpenInference spans (`openinference.span.kind`), as written by Phoenix and smolagents, flat or nested |
| `langsmith` | LangSmith and LangChain run trees (`run_type`, `child_runs`) |
| `anthropic_messages` | Messages API transcripts with `tool_use` and `tool_result` blocks |
| `openai_messages` | OpenAI chat transcripts with `tool_calls` and `tool` messages, as a list or under `messages` |
| `agent_chat` | Multi-agent chats from AutoGen and Magentic-One: `history` with `role`, `name` and `content` |
| `jsonl` | One step per line: `kind` (`model_call`, `tool_call`, `tool_result`, `error`), `name`, `started_at`, `ended_at`, `input`, `output`, `tokens_in`, `tokens_out` |

### What it shows

- **Timeline:** every step on a time axis, with durations and token counts.
- **Inspector:** input, output, error and a line diff of the files a step touched.
- **Jump to likely failure:** the step to blame, the step where it shows, the reason, and how often that rule was right on labelled runs. Other findings are one click away.
- **Comparison:** two runs aligned step by step, with a jump to the first difference.

![Two runs aligned step by step](docs/compare.png)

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

The traces are [TRAIL](https://github.com/patronus-ai/trail-benchmark), [Who&When](https://github.com/ag2ai/Agents_Failure_Attribution) and [AgentRx](https://github.com/microsoft/AgentRx), at the commits fixed in [`study/traces.py`](study/traces.py). They are fetched, not copied here. Every run's outcome is in [`results/rule-accuracy.json`](results/rule-accuracy.json). The counts do not depend on hardware.

### How much reading does it save?

Characters read until the marked step has been read, median of the same 161 runs:

| Reader | Characters |
|---|---|
| Raw file, search for error words, then read | 30,859 |
| Raw file, top to bottom | 28,602 |
| Console, steps in order | 6,339 |
| Console, findings first, then steps in order | 3,914 |

Most of the saving comes from showing each step without the conversation it repeats. The findings save a further 38%.

On the ten sample runs, where the bad step is known because [`tests/fixtures/generate.py`](tests/fixtures/generate.py) put it there and the rules always find it:

| First failure | Runs | Raw file, top to bottom | Raw file, search, then read | Console |
|---|---|---|---|---|
| Error | 3 | 12,758 | 1,819 | 346 |
| Ignored tool result | 2 | 18,634 | 1,778 | 408 |
| Retry loop | 2 | 12,255 | 12,255 | 444 |
| Drift from the task | 2 | 12,321 | 12,321 | 494 |

```
uv run --project backend python study/reading_cost.py
```

Seconds for a person to find the step, following [`docs/timed-session.md`](docs/timed-session.md):

| Reader | Raw file | Console | Command |
|---|---|---|---|
| A | | | `uv run --project backend python study/timed_session.py --reader A` |
| B | | | `uv run --project backend python study/timed_session.py --reader B` |

## Design

The hard part is naming the step to blame without reading everything. The error in the log is rarely it. The four simple checks stopped at the first failed result, and people almost never mark that step: they mark the model call that caused it, a step or more earlier.

So each rule returns two steps, the one to blame and the one where it shows. With spans, the parent span decides who asked for a failed action, because a nested agent may have run in between. Without spans it is the model call before.

A rule's weight is how often its first hit was the marked step on the first 176 runs. Steps named by several rules add up, and later steps count a little less, because the question is where the run went wrong first. This weighting adds little: taking the earliest hit of the same rules scores 30.4%. It stays because it also puts the other findings in order.

Choices made:

- **Rules instead of a model as judge.** Each finding states its reason and is the same every time, with no key and no cost per run. The price is that the rules see words, not meaning.
- **The target was fixed before the last 161 runs were scored,** and so were the rules. The history shows the order: rules in one commit, results in the next.
- **Rules that did not help were dropped:** a missing end tag, a planner that reports a stall, an instruction given twice, output printed one character per line. Loops, ignored results and drift stay although they rarely match a mark, because they explain a run even when they are not its first mistake. Their low weight puts them last.
- **Steps align on kind and tool name, then compare content.** Aligning on content would pair almost nothing, because model text differs on every run.

## Limits

- A mistake that leaves no trace in the wording is not found: wrong arithmetic, a misread table, a policy the agent broke politely.
- The rules compare words, and the word lists are English. A model that paraphrases the task can be reported as drifting.
- The accuracy figures come from failed runs. On a run that passed, a finding is a false alarm.
- The SWE-bench annotators often mark the call that reads a failure, one after the call that caused it. The rules name the cause.
- File diffs come from the arguments of edit and write calls, so they show the replaced text, not the whole file.
- Transcripts without timestamps get evenly spaced ones, so their durations mean nothing.
- There is no login. The container listens on the local machine only.
- The run list recomputes the checks for every run each time it loads, which suits hundreds of runs, not many thousands.

## Development

```
cd backend && uv run pytest
cd frontend && npm ci && npm test
cd frontend && npm run build && npx playwright install chromium && npm run test:e2e
```
