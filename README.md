# agent-run-review-console

A web console for agent traces that answers one question: at which step did this run go wrong?

![A run open at the tool result the model ignored](docs/run.png)

## Quickstart

```
docker compose up --build
```

Open <http://127.0.0.1:8000>. The console starts with ten sample runs. Open one and press **Jump to first failure**.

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
- **Jump to first failure:** the earliest of four checks, with the reason it fired.
- **Comparison:** two runs aligned step by step, with a jump to the first difference.

![Two runs aligned step by step](docs/compare.png)

## Results

Characters read before the first bad step is confirmed, median per kind of failure.

| First failure | Runs | Raw file, top to bottom | Raw file, search for error words, then read | Console |
|---|---|---|---|---|
| Error | 3 | 12,758 | 1,819 | 116 |
| Ignored tool result | 2 | 18,634 | 1,778 | 420 |
| Retry loop | 2 | 12,255 | 12,255 | 314 |
| Drift from the task | 2 | 12,321 | 12,321 | 500 |

```
uv run --project backend python study/reading_cost.py
```

Searching for error words finds the step in all five runs of the first two kinds, so a text editor already does most of the work there. It finds none of the four loops and drifts, which contain no error word, and that is where the console helps most.

The runs come from `tests/fixtures/generate.py`. It places one known bad step in each run and stops if the checks do not find it, so this table measures reading saved, not how often the checks are right. Raw numbers are in [`results/reading-cost.json`](results/reading-cost.json). They count text, so they do not depend on hardware.

Seconds for a person to find the step:

| Reader | Raw file | Console | Command |
|---|---|---|---|
| A | | | `uv run --project backend python study/timed_session.py --reader A` |
| B | | | `uv run --project backend python study/timed_session.py --reader B` |

## Design

The hard part is finding the first bad step without reading everything. Only an error is marked in the log. A loop spans several steps that each look fine, and an ignored result or a change of subject shows only against what came before.

Every format is converted to one list of steps, and four checks run on it:

1. **Error:** the first step with an error status.
2. **Retry loop:** the same tool called with the same input three times in a row, or twice when the first call failed.
3. **Ignored tool result:** a result that reads as an error, followed by model output that shares none of its distinctive words and does not acknowledge a problem.
4. **Drift from the task:** two model outputs in a row that share no distinctive word with the task, after at least one that did.

Choices made:

- **Rules instead of a model as judge.** Each finding states its reason and is the same every time, with no key and no cost per run. The price is that the checks see words, not meaning.
- **Checks run in the backend.** The page, the API and the command line give the same answer.
- **Steps align on kind and tool name, then compare content.** Aligning on content would pair almost nothing, because model text differs on every run.

## Limits

- The ignored-result and drift checks compare words. A model that paraphrases the task can be reported as drifting, and one that mentions a failed file by name while ignoring the failure is missed.
- The word lists are English.
- The retry check needs identical input. A loop that changes one argument each time is missed.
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
