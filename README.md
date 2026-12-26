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

### It names the step people blame

161 failed runs from three public datasets in which people marked the step that went wrong. The rules were fixed before these runs were scored.

| Method | Names the exact step |
|---|---|
| **This console** | **31.7%** |
| Always the third model call, the best fixed position | 20.5% |
| First step that contains an error word | 5.0% |
| First error, loop, ignored result or drift | 0.6% |

The lead over the best fixed position is 4 to 19 points (95% bootstrap interval). The groups with the clearest lead ([all groups](docs/writeup.md#results)):

| Traces | Runs | This console | Third model call |
|---|---|---|---|
| TRAIL: smolagents on GAIA questions | 55 | 47.3% | 36.4% |
| Who&When: generated agent teams | 63 | 33.3% | 19.0% |
| Who&When: Magentic-One | 25 | 12.0% | 0.0% |
| All runs of up to 8 steps | 36 | 58.3% | 47.2% |
| All runs of 9 to 20 steps | 70 | 30.0% | 21.4% |
| All runs of over 20 steps | 55 | 16.4% | 1.8% |

```
uv run --project backend python study/traces.py          # fetches the traces, about 200 MB
uv run --project backend python study/rule_accuracy.py
```

### It cuts the reading

Characters read until the marked step has been read, median of the same 161 runs:

| Reader | Characters |
|---|---|
| **Console, findings first** | **3,914** |
| Console, steps in order | 6,339 |
| Raw file, top to bottom | 28,602 |
| Raw file, search for error words, then read | 30,859 |

That is 7 times less text than reading the raw file from the top.

These are counts, so they are the same on any hardware. Every run's outcome is in [`results/`](results/), and [`docs/writeup.md`](docs/writeup.md) has the full tables, the contribution of each rule and the trade-offs.

## Design

The error in a log is rarely the step to blame. People mark the model call that caused it, a step or more earlier. So every rule returns two steps: the one to blame and the one where it shows.

- **Eleven rules,** among them: a run that never used its tools, a failed action traced back to the call that asked for it, made-up values, a tool that is named but never called, an argument the tool does not declare.
- **Blame follows the spans.** When agents are nested, the parent span decides who asked for a failed action.
- **Weights come from people.** A rule counts as much as it was right on 176 other labelled runs. The page shows that figure next to each finding.
- **No model as judge.** A finding states its reason, is the same every time, and needs no key and no cost per run.
- **Runs align on kind and tool name, then compare content,** so two runs line up even though model text differs every time.

## Development

```
cd backend && uv run pytest
cd frontend && npm ci && npm test
cd frontend && npm run build && npx playwright install chromium && npm run test:e2e
```

## Licence

MIT, see [`LICENSE`](LICENSE). The study fetches [TRAIL](https://github.com/patronus-ai/trail-benchmark), [Who&When](https://github.com/ag2ai/Agents_Failure_Attribution) and [AgentRx](https://github.com/microsoft/AgentRx) from their authors, each under the MIT licence; no traces are copied into this repository.
