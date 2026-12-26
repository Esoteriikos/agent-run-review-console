"""Damaged traces and traces over the limits get an answer that says what is wrong, never a 500."""

import copy
import json

import pytest
from fastapi.testclient import TestClient

from review_console import compare, ingest
from review_console.api import AsciiJSON, create_app
from review_console.store import Store
from tests.conftest import RUNS

AT = "2026-12-20T09:00:00Z"
SPAN = {
    "name": "chat m",
    "context": {"trace_id": "t", "span_id": "1"},
    "parent_id": None,
    "start_time": AT,
    "end_time": AT,
    "status": {"status_code": "OK"},
    "attributes": {
        "gen_ai.operation.name": "chat",
        "gen_ai.request.model": "m",
        "gen_ai.usage.input_tokens": 5,
        "gen_ai.output.messages": "[]",
    },
}
CALL = {"id": "c", "type": "function", "function": {"name": "read", "arguments": '{"path": "a"}'}}
SAMPLES = {
    "jsonl": [
        {"run": {"id": "r", "name": "n", "task": "t"}},
        {"kind": "model_call", "name": "m", "started_at": AT, "ended_at": AT, "tokens_in": 1},
        {
            "kind": "tool_call",
            "name": "edit",
            "input": {"path": "a"},
            "files": [{"path": "a", "before": "x", "after": "y"}],
        },
        {"kind": "tool_result", "name": "edit", "output": "done", "status": "ok"},
    ],
    "otel": [SPAN, {**SPAN, "context": {"trace_id": "t", "span_id": "2"}, "parent_id": "1"}],
    "openinference": {
        "trace_id": "t",
        "spans": [
            {
                "span_id": "1",
                "span_name": "step",
                "timestamp": AT,
                "duration": "PT1S",
                "span_attributes": {
                    "openinference.span.kind": "LLM",
                    "llm.model_name": "m",
                    "llm.output_messages.0.message.content": "x",
                },
                "child_spans": [
                    {
                        "span_id": "2",
                        "span_name": "tool",
                        "timestamp": AT,
                        "duration": "PT1S",
                        "span_attributes": {
                            "openinference.span.kind": "TOOL",
                            "tool.name": "read",
                            "output.value": "y",
                        },
                        "child_spans": [],
                    }
                ],
            }
        ],
    },
    "langsmith": {
        "id": "1",
        "name": "agent",
        "run_type": "chain",
        "start_time": AT,
        "end_time": AT,
        "inputs": {"input": "task"},
        "outputs": {"output": "x"},
        "child_runs": [
            {
                "id": "2",
                "name": "m",
                "run_type": "llm",
                "start_time": AT,
                "end_time": AT,
                "inputs": {"messages": []},
                "outputs": {"generations": [[{"text": "x"}]]},
                "extra": {"usage_metadata": {"input_tokens": 1}},
            },
            {"id": "3", "name": "t", "run_type": "tool", "start_time": AT, "error": "bad"},
        ],
    },
    "anthropic_messages": {
        "model": "m",
        "messages": [
            {"role": "user", "content": "task"},
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "x"},
                    {"type": "tool_use", "id": "c", "name": "read", "input": {"path": "a"}},
                ],
                "usage": {"input_tokens": 1, "output_tokens": 2},
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "c", "content": "y", "is_error": True}
                ],
            },
        ],
    },
    "openai_messages": {
        "messages": [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "task"},
            {"role": "assistant", "content": None, "tool_calls": [CALL]},
            {"role": "tool", "tool_call_id": "c", "content": "y"},
        ]
    },
    "agent_chat": {
        "question": "task",
        "history": [
            {"role": "planner", "name": "planner", "content": "do it"},
            {"role": "coder", "name": "coder", "content": "```python\nx\n```"},
        ],
    },
    "internal": {
        "id": "r",
        "name": "n",
        "task": "t",
        "source_format": "jsonl",
        "metadata": {},
        "steps": [
            {
                "index": 0,
                "kind": "model_call",
                "name": "m",
                "started_at": 1,
                "ended_at": 2,
                "status": "ok",
                "files": [{"path": "a", "before": None, "after": "x"}],
            }
        ],
    },
}
# Each replaces one value at a time, everywhere in every sample.
WRONG = [
    None,
    "",
    "text",
    -1,
    1e400,
    float("nan"),
    10**30,
    True,
    [],
    {},
    [None],
    {"a": []},
    "\ud800",
]


def places(node, path=()):
    items = node.items() if isinstance(node, dict) else enumerate(node)
    for key, value in list(items):
        yield (*path, key)
        if isinstance(value, dict | list):
            yield from places(value, (*path, key))


def damaged(sample):
    for path in places(sample):
        for wrong in [KeyError, *WRONG]:
            doc = copy.deepcopy(sample)
            node = doc
            for key in path[:-1]:
                node = node[key]
            if wrong is KeyError:
                del node[path[-1]]
            else:
                node[path[-1]] = wrong
            yield path, wrong, doc


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    app = create_app(
        db_path=":memory:",
        fixtures=None,
        static_dir=tmp_path_factory.mktemp("none"),
        max_upload_mb=0.5,
        max_steps=1000,
    )
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def post(client, body, **options):
    if isinstance(body, str):
        body = body.encode("utf-8", "surrogatepass")
    return client.post("/api/runs", content=body, **options)


@pytest.mark.parametrize("name", SAMPLES)
def test_the_undamaged_sample_is_read(client, name):
    r = post(client, json.dumps(SAMPLES[name]))
    assert r.status_code == 201, r.text
    assert r.json()["step_count"] >= 1


@pytest.mark.parametrize("name", SAMPLES)
def test_one_wrong_value_anywhere_is_read_or_refused(name):
    """Reads, stores and sends every damaged document, without the HTTP client to save time."""
    store = Store()
    failed, refused, total = [], 0, 0
    for path, wrong, doc in damaged(SAMPLES[name]):
        total += 1
        try:
            run = ingest.load(json.dumps(doc))
            store.put(run)
            AsciiJSON([store.summary(run.id), store.outline(run.id), store.steps(run.id)])
            compare.align(store.signatures(run.id), store.signatures(run.id))
            assert store.get(run.id).to_dict() == run.to_dict()
        except ingest.TraceError:
            refused += 1
        except Exception as e:
            failed.append((path, wrong, repr(e)))
    assert not failed, f"{len(failed)} of {total}: {failed[:5]}"
    assert 0 < refused < total


@pytest.mark.parametrize("name", SAMPLES)
def test_the_server_answers_a_damaged_document(client, name):
    for path, wrong, doc in list(damaged(SAMPLES[name]))[::29]:
        r = post(client, json.dumps(doc))
        assert r.status_code in (201, 400), (path, wrong, r.text)
        if r.status_code == 201:
            run = client.get(f"/api/runs/{r.json()['id']}")
            assert run.status_code == 200, (path, wrong)
        else:
            assert r.json()["detail"].startswith("could not parse trace: ")


@pytest.mark.parametrize("run_id", ["a/b", "..", "", "x?y#z", "é ü", "q" * 500])
def test_any_run_id_can_be_opened(client, run_id):
    rows = [{"run": {"id": run_id}}, {"kind": "tool_call", "name": "t"}]
    r = post(client, "\n".join(map(json.dumps, rows)))
    assert r.status_code == 201, r.text
    assert client.get(f"/api/runs/{r.json()['id']}").status_code == 200


@pytest.mark.parametrize("file", ["01-clean-jsonl.jsonl", "02-first-error-otel.json"])
def test_a_file_cut_off_anywhere_is_read_or_refused(client, file):
    body = (RUNS / file).read_bytes()
    for part in range(1, 40):
        assert post(client, body[: len(body) * part // 40]).status_code in (201, 400)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"\x00\x01\x02",
        b"null",
        b"[]",
        b"{}",
        b"[" * 100_000,
        b'{"messages":' + b"[" * 50_000 + b"]" * 50_000 + b"}",
        b'{"a":' * 50_000 + b"1" + b"}" * 50_000,
        b'{"kind": "model_call"}\n{"kind": ',
        "{}".encode("utf-16"),
    ],
    ids=lambda b: repr(b[:14]),
)
def test_not_a_trace(client, body):
    r = post(client, body)
    assert r.status_code == 400, r.text
    assert r.json()["detail"]


def test_bytes_that_are_not_utf8_and_a_byte_order_mark_are_read(client):
    row = b'{"kind": "tool_result", "name": "read", "output": "caf\xe9"}'
    r = post(client, b"\xef\xbb\xbf" + row)
    assert r.status_code == 201, r.text
    step = client.get(f"/api/runs/{r.json()['id']}/steps/0").json()
    assert step["output"] == "caf\ufffd"


def test_every_format_refuses_the_others(client):
    for fmt in ingest.FORMATS:
        for name, sample in SAMPLES.items():
            r = post(client, json.dumps(sample), params={"format": fmt})
            assert r.status_code in (201, 400), (fmt, name, r.text)


def test_uploads_over_the_size_limit(client):
    body = b" " * 500_001
    whole = post(client, body)
    in_parts = client.post("/api/runs", content=iter([body[:300_000], body[300_000:]]))
    form = client.post("/api/runs", files={"file": ("run.json", body)})
    for r in (whole, in_parts, form):
        assert r.status_code == 413
        assert r.json()["detail"] == "the upload is larger than 0.5 MB"


def test_a_form_has_to_say_how_large_it_is(client):
    r = client.post(
        "/api/runs",
        content=iter([b"--x\r\n"]),
        headers={"content-type": "multipart/form-data; boundary=x"},
    )
    assert r.status_code == 411


def test_runs_over_the_step_limit(client):
    rows = [json.dumps({"kind": "tool_call", "name": "t"})] * 1001
    r = post(client, "\n".join(rows))
    assert r.status_code == 413
    assert r.json()["detail"] == "trace has 1,001 steps, the limit is 1,000"
    assert post(client, "\n".join(rows[1:])).status_code == 201


def test_steps_come_in_pages(client):
    rows = [json.dumps({"kind": "tool_call", "name": f"t{n}"}) for n in range(30)]
    run = post(client, "\n".join(rows)).json()
    page = client.get(f"/api/runs/{run['id']}/steps", params={"offset": 10, "limit": 5}).json()
    assert [s["name"] for s in page] == ["t10", "t11", "t12", "t13", "t14"]
    for bad in ({"limit": 0}, {"limit": 1001}, {"offset": -1}):
        assert client.get(f"/api/runs/{run['id']}/steps", params=bad).status_code == 422
    assert client.get(f"/api/runs/{run['id']}/steps/{10**30}").status_code == 404
