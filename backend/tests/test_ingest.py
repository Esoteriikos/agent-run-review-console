import json

import pytest

from review_console import ingest
from review_console.ingest import anthropic_messages, jsonl_steps, langsmith, otel_genai
from tests.conftest import RUNS, fixture_names, load_fixture


@pytest.mark.parametrize("name", fixture_names())
def test_every_fixture_is_detected_and_has_steps(name, manifest):
    entry = next(r for r in manifest["runs"] if r["file"] == name)
    text = (RUNS / name).read_text(encoding="utf-8")
    fmt, _ = ingest.detect(text)
    assert fmt == entry["format"]
    run = ingest.load(text, name=name)
    assert run.source_format == entry["format"]
    assert len(run.steps) == entry["step_count"]
    assert run.task == entry["task"]
    assert [s.index for s in run.steps] == list(range(len(run.steps)))
    assert all(
        run.steps[i].started_at <= run.steps[i + 1].started_at for i in range(len(run.steps) - 1)
    )
    assert run.tokens_in > 0 and run.tokens_out > 0
    kinds = {s.kind for s in run.steps}
    assert {"model_call", "tool_call", "tool_result"} <= kinds


def test_jsonl_header_and_kinds():
    text = "\n".join(
        [
            json.dumps({"run": {"id": "abc", "name": "demo", "task": "fix it", "owner": "me"}}),
            json.dumps(
                {
                    "kind": "model_call",
                    "name": "m",
                    "started_at": 1_700_000_001_000,
                    "ended_at": 1_700_000_001_500,
                    "output": "ok",
                    "tokens_in": 5,
                    "tokens_out": 2,
                }
            ),
            json.dumps(
                {
                    "kind": "tool_call",
                    "name": "write_file",
                    "started_at": 1_700_000_001_600,
                    "ended_at": 1_700_000_001_600,
                    "input": {"path": "a.txt", "content": "new"},
                }
            ),
            json.dumps(
                {
                    "kind": "tool_result",
                    "name": "write_file",
                    "started_at": 1_700_000_001_600,
                    "ended_at": 1_700_000_001_700,
                    "output": "Error: disk full",
                    "is_error": True,
                }
            ),
            json.dumps(
                {
                    "kind": "error",
                    "name": "agent",
                    "started_at": 1_700_000_001_800,
                    "error": "gave up",
                }
            ),
        ]
    )
    run = ingest.load(text)
    assert run.id == "abc" and run.name == "demo" and run.task == "fix it"
    assert run.metadata == {"owner": "me"}
    assert [s.kind for s in run.steps] == ["model_call", "tool_call", "tool_result", "error"]
    assert run.steps[1].files[0].path == "a.txt" and run.steps[1].files[0].after == "new"
    assert run.steps[2].status == "error" and run.steps[2].error == "Error: disk full"
    assert run.steps[3].status == "error" and run.steps[3].ended_at == 1_700_000_001_800


def test_jsonl_rejects_unknown_kind_and_bad_json():
    with pytest.raises(ValueError, match="not steps"):
        ingest.detect('{"kind": "banana"}\n{"kind": "error"}')
    with pytest.raises(ValueError, match="line 2"):
        jsonl_steps.parse_lines('{"kind": "error"}\nnot json')
    with pytest.raises(ValueError, match="empty"):
        ingest.detect("   ")
    with pytest.raises(ValueError, match="unrecognised"):
        ingest.detect('{"hello": "world"}')
    with pytest.raises(ValueError, match="unknown format"):
        ingest.load("{}", fmt="xml")


def test_otel_accepts_plain_span_list_with_dict_attributes():
    spans = [
        {
            "name": "invoke_agent",
            "startTimeUnixNano": 1_000_000_000,
            "endTimeUnixNano": 9_000_000_000,
            "attributes": {
                "gen_ai.operation.name": "invoke_agent",
                "gen_ai.input.messages": json.dumps(
                    [{"role": "user", "content": "write the report"}]
                ),
            },
        },
        {
            "name": "chat gpt",
            "startTimeUnixNano": 1_000_000_000,
            "endTimeUnixNano": 2_000_000_000,
            "attributes": {
                "gen_ai.operation.name": "chat",
                "gen_ai.request.model": "gpt",
                "gen_ai.usage.input_tokens": 11,
                "gen_ai.usage.output_tokens": 7,
            },
            "events": [
                {
                    "name": "gen_ai.choice",
                    "attributes": {"gen_ai.event.content": "the report says hi"},
                }
            ],
        },
        {
            "name": "execute_tool ls",
            "startTimeUnixNano": 3_000_000_000,
            "endTimeUnixNano": 4_000_000_000,
            "attributes": {
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": "ls",
                "gen_ai.tool.call.arguments": '{"path": "."}',
                "gen_ai.tool.call.result": "a.txt",
            },
            "status": {"code": 2, "message": "exit 1"},
        },
        {
            "name": "GET /health",
            "startTimeUnixNano": 5_000_000_000,
            "endTimeUnixNano": 5_000_000_000,
        },
    ]
    assert otel_genai.looks_like(spans)
    run = ingest.load(json.dumps(spans))
    assert run.source_format == "otel"
    assert run.task == "write the report"
    assert [s.kind for s in run.steps] == ["model_call", "tool_call", "tool_result"]
    m, c, r = run.steps
    assert m.name == "gpt" and m.tokens_in == 11 and m.output == "the report says hi"
    assert m.started_at == 1000 and m.ended_at == 2000
    assert c.input == {"path": "."} and c.started_at == 3000 and c.ended_at == 4000
    assert r.status == "error" and r.error == "exit 1" and r.output == "a.txt"


def test_otel_otlp_attribute_list_is_unwrapped():
    fx = json.loads((RUNS / "02-first-error-otel.json").read_text(encoding="utf-8"))
    span = fx["resourceSpans"][0]["scopeSpans"][0]["spans"][1]
    attrs = otel_genai.attributes_of(span)
    assert attrs["gen_ai.operation.name"] == "chat"
    assert isinstance(attrs["gen_ai.usage.input_tokens"], int)


def test_langsmith_tree_is_flattened_with_tokens_and_errors():
    doc = {
        "id": "root",
        "name": "AgentExecutor",
        "run_type": "chain",
        "start_time": "2026-01-01T00:00:00Z",
        "end_time": "2026-01-01T00:00:10Z",
        "inputs": {"input": "summarise the invoice"},
        "child_runs": [
            {
                "id": "l1",
                "name": "ChatOpenAI",
                "run_type": "llm",
                "start_time": "2026-01-01T00:00:01Z",
                "end_time": "2026-01-01T00:00:02Z",
                "inputs": {"messages": []},
                "outputs": {
                    "generations": [[{"text": "reading invoice"}]],
                    "llm_output": {"token_usage": {"prompt_tokens": 20, "completion_tokens": 4}},
                },
                "extra": {"invocation_params": {"model": "gpt-x"}},
            },
            {
                "id": "t1",
                "name": "read_file",
                "run_type": "tool",
                "start_time": "2026-01-01T00:00:03Z",
                "end_time": "2026-01-01T00:00:04Z",
                "inputs": {"input": {"path": "invoice.pdf"}},
                "outputs": None,
                "error": "FileNotFoundError: invoice.pdf",
            },
            {
                "id": "c1",
                "name": "Nested",
                "run_type": "chain",
                "start_time": "2026-01-01T00:00:05Z",
                "end_time": "2026-01-01T00:00:06Z",
                "inputs": {},
                "child_runs": [
                    {
                        "id": "l2",
                        "name": "ChatOpenAI",
                        "run_type": "llm",
                        "start_time": "2026-01-01T00:00:05Z",
                        "end_time": "2026-01-01T00:00:06Z",
                        "inputs": {},
                        "outputs": {"generations": [[{"text": "done"}]]},
                        "prompt_tokens": 3,
                        "completion_tokens": 1,
                    }
                ],
            },
        ],
    }
    assert langsmith.looks_like(doc)
    run = ingest.load(json.dumps(doc))
    assert run.source_format == "langsmith" and run.task == "summarise the invoice"
    assert [s.kind for s in run.steps] == ["model_call", "tool_call", "tool_result", "model_call"]
    assert run.steps[0].name == "gpt-x" and run.steps[0].tokens_in == 20
    assert run.steps[1].input == {"path": "invoice.pdf"}
    assert run.steps[2].status == "error" and "FileNotFound" in run.steps[2].error
    assert run.steps[3].tokens_in == 3 and run.steps[3].output == "done"


def test_anthropic_transcript_without_timestamps_gets_synthetic_times():
    doc = {
        "model": "claude-x",
        "messages": [
            {"role": "user", "content": "rename the function"},
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "I will edit the file"},
                    {
                        "type": "tool_use",
                        "id": "tu1",
                        "name": "edit_file",
                        "input": {"path": "a.py", "old_string": "f", "new_string": "g"},
                    },
                ],
                "usage": {"input_tokens": 9, "output_tokens": 4},
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tu1",
                        "content": "Error: no match",
                        "is_error": True,
                    }
                ],
            },
            {"role": "assistant", "content": "The edit failed; retrying."},
        ],
    }
    assert anthropic_messages.looks_like(doc)
    run = ingest.load(json.dumps(doc))
    assert run.source_format == "anthropic_messages"
    assert run.task == "rename the function"
    assert run.metadata["synthetic_times"] is True
    assert [s.kind for s in run.steps] == ["model_call", "tool_call", "tool_result", "model_call"]
    assert run.steps[0].tokens_in == 9
    assert run.steps[1].files[0].before == "f" and run.steps[1].files[0].after == "g"
    assert run.steps[2].status == "error" and run.steps[2].name == "edit_file"
    assert run.steps[3].started_at > run.steps[2].started_at


def test_internal_format_round_trips():
    run = load_fixture("01-clean-jsonl.jsonl")
    again = ingest.load(run.to_json())
    assert again.source_format == "jsonl"
    assert again.to_dict() == run.to_dict()
