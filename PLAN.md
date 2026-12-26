# Plan: agent-run-review-console

From the roadmap in `Github_Updates/github-roadmap.md`. Standards in `Github_Updates/projects/STANDARDS.md`.

**Key features:** run timeline, side-by-side comparison, jump to first bad step.

## Status

Level 1 done. Level 2 in progress: reading cost measured, timed session with
readers still to run.

## The question

How fast can a person find the step where an agent run went wrong?

An agent run is a sequence of model calls, tool calls and tool results, often
hundreds of steps long. When the run ends with the wrong result, somebody has
to find the first step that went bad: the error nobody handled, the tool
called in a loop, the tool result the model read and ignored, or the point
where the agent quietly started solving a different problem. Today that means
scrolling through a JSON or JSONL log.

## Baseline

Reading the raw log: open the JSON or JSONL file in an editor, search for
"error", scroll, read inputs and outputs until the bad step is found. This is
what people do now, so it is the baseline for every measurement.
`study/reading_cost.py` counts the text read before the bad step is confirmed,
raw file versus console. `study/timed_session.py` times a person doing both.

## The hard problem

Summarising a long tool-call trace so the first bad step is found without
reading everything. Four kinds of bad step matter, and only the first is
visible by searching for a word:

1. **First error:** a step whose status is error, or a tool result carrying an
   error. Easy to find by search, so this is the floor.
2. **First retry loop:** the same tool called with the same input two or more
   times. No single step is marked bad; the pattern spans several steps.
3. **First ignored tool result:** a tool returns an error or a surprising
   value and the next model output carries on as though it had succeeded,
   sharing none of the result's distinctive words.
4. **First drift from the task:** the model output stops mentioning any of the
   task's distinctive words and starts on something else.

The console computes all four from the normalised steps with plain heuristics
(no model calls), reports every hit with the reason, and offers the earliest as
"jump to first failure". The heuristics are documented in `backend/review_console/heuristics.py`
and tested against sample runs that each hold one known bad step.

## Trace formats

Two input formats are accepted directly and normalised into one internal model:

- **OpenTelemetry GenAI spans** as JSON: a list of spans (or an OTLP
  `resourceSpans` export) with `gen_ai.*` attributes per the GenAI semantic
  conventions. Spans with `gen_ai.operation.name` of `chat`, `text_completion`
  or `generate_content` become model calls; `execute_tool` spans become tool
  calls with their result; span status `ERROR` becomes an error step.
- **Steps JSONL:** one object per line with `kind` (`model_call`, `tool_call`,
  `tool_result`, `error`), timestamps, input, output, token counts.

Converters exist for public framework export formats:

- **LangSmith / LangChain run trees** (`run_type`, `inputs`, `outputs`,
  `child_runs`, `start_time`, `end_time`, `error`).
- **Anthropic Messages API transcripts** (a `messages` list whose content
  blocks include `tool_use` and `tool_result`).

Internal model (see `backend/review_console/model.py`): a `Run` has an id, a
name, the task text, and ordered `Step`s. A `Step` has an index, kind, name,
start and end time, duration, status, input, output, token counts, an optional
error text, and the files it touched with before and after content.

## Done criteria

Level 1 (works):

- `docker compose up`, `run.sh` or `run.ps1` builds the frontend and starts the
  backend with the ten sample runs loaded, at one URL.
- Upload a run in any of the four formats, list runs, open a run, see the
  timeline with durations and token counts, inspect a step with input, output
  and file diffs, compare two runs aligned by step, jump to the first failure.
- Ten sample runs covering each kind of failure, used by tests and as demo
  data. Backend tests with pytest, frontend tests with Vitest, one
  Playwright flow that opens a run and jumps to the planted failure. CI runs
  all three on every push.

Level 2 (measured): reading cost and a timed session on the sample runs, raw
JSON versus console, numbers in `results/` and the README.

Level 3 (hard part): heuristics that beat the simple ones here on a set of
real traces, with tests that show each heuristic finds the planted step and
how often it fires wrongly.

Level 4 (proven): runs with tens of thousands of steps, upload limits stated,
write-up.

## Decisions

- Heuristics run in the backend in Python, not in the browser, so the same
  code is tested with pytest and served to the UI.
- SQLite through the standard library, one database file, no ORM. Runs are
  stored whole as JSON plus a steps table for listing and alignment.
- All request threads share one SQLite connection behind a lock. One connection
  each would not work with the in-memory database the tests and demo use.
- Frontend has no router dependency; the URL hash holds the view state.
- Timeline is plain SVG, no chart library.
- Sample runs live in `tests/fixtures/`, written by a deterministic script and
  committed. A test checks that the script still produces the same files.
- When comparing runs, tool calls match on input and output, model calls on
  output only. Model inputs carry the whole conversation, so one early
  difference would mark every later step as changed.
- The scripted measurement counts characters instead of seconds. A script has no
  reading speed, and page load time says nothing about finding a step.
