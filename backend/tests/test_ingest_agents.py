"""The three formats real agent traces come in: OpenInference spans, OpenAI chats, agent chats."""

import json

import pytest

from review_console import ingest


def span(span_id, parent, kind, at, *, name="span", status="Ok", children=(), **attributes):
    return {
        "span_id": span_id,
        "parent_span_id": parent,
        "span_name": name,
        "timestamp": f"2025-03-19T16:38:{at:02d}.000000Z",
        "duration": "PT1.5S",
        "status_code": status,
        "span_attributes": {"openinference.span.kind": kind, **attributes},
        "child_spans": list(children),
    }


def smolagents_trace():
    reply = {"role": "assistant", "content": "I will search.", "tool_calls": None}
    model = span(
        "m1",
        "s1",
        "LLM",
        2,
        **{
            "llm.model_name": "o3-mini",
            "input.value": json.dumps({"messages": [{"role": "user", "content": "hi"}]}),
            "output.value": json.dumps(reply),
            "llm.token_count.prompt": 7,
            "llm.token_count.completion": 3,
            "llm.tools.0.tool.json_schema": json.dumps(
                {
                    "type": "function",
                    "function": {
                        "name": "web_search",
                        "parameters": {"properties": {"query": {}}},
                    },
                }
            ),
        },
    )
    tool = span(
        "t1",
        "s1",
        "TOOL",
        4,
        status="Error",
        **{
            "tool.name": "web_search",
            "input.value": json.dumps({"args": [], "kwargs": {"query": "moa"}}),
        },
    )
    tool["events"] = [{"name": "exception", "attributes": {"exception.message": "No results"}}]
    step = span("s1", "a1", "CHAIN", 1, name="Step 1", status="Error", children=[model, tool])
    code = span(
        "s2",
        "a1",
        "CHAIN",
        8,
        name="Step 2",
        **{"input.value": '{"memory_step": "ActionStep()"}', "output.value": "Execution logs:\n4"},
    )
    broken = span("s3", "a1", "CHAIN", 9, name="Step 3", status="Error")
    broken["status_message"] = "InterpreterError: no such name"
    agent = span(
        "a1",
        None,
        "AGENT",
        0,
        name="CodeAgent.run",
        children=[step, code, broken],
        **{"input.value": json.dumps({"task": "Count the moa species."})},
    )
    return {"trace_id": "x", "spans": [agent]}


def test_openinference_spans_nested_in_child_spans():
    run = ingest.load(json.dumps(smolagents_trace()))
    assert run.source_format == "otel"
    assert run.task == "Count the moa species."
    assert [(s.kind, s.name, s.status) for s in run.steps] == [
        ("model_call", "o3-mini", "ok"),
        ("tool_call", "web_search", "ok"),
        ("tool_result", "web_search", "error"),
        ("tool_result", "run_code", "ok"),
        ("error", "Step 3", "error"),
    ]
    model, call, result, _, broken = run.steps
    assert (model.output, model.tokens_in, model.tokens_out) == ("I will search.", 7, 3)
    assert model.duration_ms == 1500
    assert call.input == {"query": "moa"}
    assert result.error == "No results"
    assert broken.error == "InterpreterError: no such name"
    assert run.metadata["tools"] == {"web_search": ["query"]}


def test_a_step_that_repeats_its_tools_output_is_not_shown_twice():
    doc = smolagents_trace()
    step = doc["spans"][0]["child_spans"][0]
    step["status_code"] = step["child_spans"][1]["status_code"] = "Ok"
    step["span_attributes"] |= {"input.value": '{"memory_step": "A"}', "output.value": "page"}
    step["child_spans"][1]["span_attributes"]["output.value"] = "page"
    run = ingest.load(json.dumps(doc))
    assert [s.output for s in run.steps].count("page") == 1


def test_deeply_nested_spans_do_not_overflow_the_stack():
    inner = span("m", "p", "LLM", 1, **{"output.value": "done"})
    for n in range(3000):
        inner = span(f"c{n}", "p", "CHAIN", 1, children=[inner])
    run = ingest.otel_genai.convert({"spans": [inner]})
    assert [s.output for s in run.steps] == ["done"]


OPENAI = [
    {"role": "system", "content": "You help with orders."},
    {"role": "user", "content": "Where is order 7?"},
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": "c1", "function": {"name": "get_order", "arguments": '{"order_id": "7"}'}}
        ],
    },
    {"role": "tool", "tool_call_id": "c1", "content": "Error: order not found"},
    {"role": "assistant", "content": "I cannot find it."},
]


@pytest.mark.parametrize("doc", [OPENAI, {"messages": OPENAI}], ids=["list", "object"])
def test_openai_messages(doc):
    run = ingest.load(json.dumps(doc))
    assert run.source_format == "openai_messages"
    assert run.task == "Where is order 7?"
    assert [(s.kind, s.name, s.status) for s in run.steps] == [
        ("model_call", "model", "ok"),
        ("tool_call", "get_order", "ok"),
        ("tool_result", "get_order", "error"),
        ("model_call", "model", "ok"),
    ]
    assert run.steps[0].input == {"user": "Where is order 7?"}
    assert run.steps[1].input == {"order_id": "7"}
    assert [s.attributes["message_index"] for s in run.steps] == [2, 2, 3, 4]
    assert run.metadata["system"] == "You help with orders."


def test_anthropic_transcripts_are_still_recognised():
    doc = {
        "messages": [
            {"role": "user", "content": "Read a.txt"},
            {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "t", "name": "read", "input": {}}],
            },
        ]
    }
    assert ingest.detect(json.dumps(doc))[0] == "anthropic_messages"


def test_agent_chat():
    doc = {
        "question": "How many?",
        "history": [
            {"role": "human", "content": "How many?"},
            {"role": "assistant", "name": "Coder", "content": "```python\nprint(x)\n```"},
            {
                "role": "user",
                "name": "Computer_terminal",
                "content": "exitcode: 1 (failed)\nNameError",
            },
            {"role": "user", "name": "Computer_terminal", "content": "exitcode: 0 (ok)\n4"},
            {"role": "Orchestrator (thought)", "content": "Done."},
        ],
    }
    run = ingest.load(json.dumps(doc))
    assert run.source_format == "agent_chat"
    assert [(s.kind, s.name, s.status) for s in run.steps] == [
        ("model_call", "Coder", "ok"),
        ("tool_result", "Computer_terminal", "error"),
        ("tool_result", "Computer_terminal", "ok"),
        ("model_call", "Orchestrator (thought)", "ok"),
    ]
    assert [s.attributes["message_index"] for s in run.steps] == [1, 2, 3, 4]
