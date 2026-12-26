import json

import pytest
from fastapi.testclient import TestClient

from review_console.api import create_app
from tests.conftest import RUNS, fixture_names


@pytest.fixture
def client(tmp_path):
    app = create_app(
        db_path=str(tmp_path / "db.sqlite"), fixtures=None, static_dir=tmp_path / "none"
    )
    with TestClient(app) as c:
        yield c


@pytest.fixture
def demo(tmp_path):
    app = create_app(
        db_path=str(tmp_path / "db.sqlite"), fixtures=RUNS, static_dir=tmp_path / "none"
    )
    with TestClient(app) as c:
        yield c


def test_health_and_formats(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["runs"] == 0
    f = client.get("/api/formats").json()
    assert "otel" in f["formats"] and "retry_loop" in f["heuristics"]


@pytest.mark.parametrize("name", fixture_names())
def test_upload_each_fixture_as_raw_body(client, name, manifest):
    entry = next(r for r in manifest["runs"] if r["file"] == name)
    r = client.post("/api/runs", content=(RUNS / name).read_bytes(), params={"name": name})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["source_format"] == entry["format"]
    assert body["step_count"] == entry["step_count"]
    planted = entry["planted"]
    if planted:
        assert body["failures"]["earliest"]["step_index"] == planted["step_index"]
    else:
        assert body["failures"]["earliest"] is None


def test_upload_as_multipart_file_and_forced_format(client):
    path = RUNS / "01-clean-jsonl.jsonl"
    with path.open("rb") as fh:
        r = client.post(
            "/api/runs",
            files={"file": (path.name, fh, "application/x-ndjson")},
            params={"format": "jsonl"},
        )
    assert r.status_code == 201
    assert r.json()["name"] == "01-clean-jsonl"
    assert client.get("/api/runs").json()[0]["id"] == r.json()["id"]


def test_upload_rejects_garbage_and_wrong_format(client):
    assert client.post("/api/runs", content=b"not json at all").status_code == 400
    assert client.post("/api/runs", content=b'{"hello": 1}').status_code == 400
    r = client.post("/api/runs", content=b'{"messages": []}', params={"format": "otel"})
    assert r.status_code == 400
    assert client.post("/api/runs", content=b"", params={"format": "jsonl"}).status_code == 400


def test_fixtures_are_loaded_on_startup_and_listed(demo):
    runs = demo.get("/api/runs").json()
    assert len(runs) == 10
    names = sorted(r["name"] for r in runs)
    assert names[0] == "01-clean-jsonl" and names[-1] == "10-task-drift-langsmith"
    clean = next(r for r in runs if r["name"] == "01-clean-jsonl")
    assert clean["earliest_failure"] is None
    loop = next(r for r in runs if r["name"] == "05-retry-loop-jsonl")
    assert loop["earliest_failure"]["heuristic"] == "retry_loop"


def test_get_run_steps_step_and_failures(demo):
    run_id = next(
        r["id"] for r in demo.get("/api/runs").json() if r["name"] == "07-ignored-result-jsonl"
    )
    run = demo.get(f"/api/runs/{run_id}").json()
    assert len(run["steps"]) == run["step_count"]
    assert run["failures"]["earliest"]["heuristic"] == "ignored_result"
    steps = demo.get(f"/api/runs/{run_id}/steps", params={"kind": "tool_call"}).json()
    assert steps and all(s["kind"] == "tool_call" for s in steps)
    idx = run["failures"]["earliest"]["step_index"]
    step = demo.get(f"/api/runs/{run_id}/steps/{idx}").json()
    assert step["index"] == idx and step["kind"] == "tool_result"
    assert demo.get(f"/api/runs/{run_id}/steps/9999").status_code == 404
    assert demo.get(f"/api/runs/{run_id}/failures").json() == run["failures"]
    assert demo.get("/api/runs/nope").status_code == 404


def test_compare_and_delete(demo):
    runs = {r["name"]: r["id"] for r in demo.get("/api/runs").json()}
    a, b = runs["01-clean-jsonl"], runs["05-retry-loop-jsonl"]
    res = demo.get("/api/compare", params={"a": a, "b": b}).json()
    assert res["a"]["id"] == a and res["b"]["id"] == b
    assert len(res["pairs"]) >= max(res["a"]["step_count"], res["b"]["step_count"])
    assert res["b_failures"]["earliest"]["heuristic"] == "retry_loop"
    assert demo.get("/api/compare", params={"a": a, "b": "missing"}).status_code == 404
    assert demo.delete(f"/api/runs/{a}").status_code == 204
    assert demo.delete(f"/api/runs/{a}").status_code == 404
    assert len(demo.get("/api/runs").json()) == 9


def test_static_frontend_is_served_when_built(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>console</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    app = create_app(db_path=":memory:", fixtures=None, static_dir=dist)
    with TestClient(app) as c:
        assert c.get("/").text == "<html>console</html>"
        assert c.get("/runs/abc").text == "<html>console</html>"  # SPA fallback
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert c.get("/api/health").status_code == 200


def test_cli_inspect_prints_failures(capsys):
    from review_console.cli import main

    rc = main(["inspect", str(RUNS / "03-first-error-jsonl.jsonl")])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["failures"]["earliest"]["heuristic"] == "first_error"
    rc = main(["inspect", str(RUNS / "manifest-does-not-exist.json")])
    assert rc == 1


def test_upload_with_the_content_type_curl_sends(client):
    # `curl --data-binary @file` labels the body as a form.
    r = client.post(
        "/api/runs",
        content=(RUNS / "10-task-drift-langsmith.json").read_bytes(),
        params={"name": "my-run"},
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 201
    assert r.json()["name"] == "my-run"


def test_multipart_upload_without_a_file_is_a_client_error(client):
    assert client.post("/api/runs", files={"other": (None, "text")}).status_code == 400
