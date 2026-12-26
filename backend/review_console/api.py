"""FastAPI service: upload, list, fetch, find failures, compare."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile

from . import __version__, ingest
from .compare import align
from .heuristics import HEURISTICS, find_failures
from .model import Run
from .store import Store

# Read by hand in `upload`, so the API docs need telling what the body can be.
UPLOAD_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {"file": {"type": "string", "format": "binary"}},
                }
            },
            "application/json": {"schema": {}},
        },
    }
}

FIXTURE_DIR_DEFAULT = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "runs"
STATIC_DIR_DEFAULT = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def load_fixtures(store: Store, directory: Path) -> int:
    n = 0
    for path in sorted(directory.glob("*")):
        if path.suffix not in (".json", ".jsonl"):
            continue
        run = ingest.load(path.read_text(encoding="utf-8"), name=path.stem)
        store.put(run)
        n += 1
    return n


def create_app(
    db_path: str | None = None,
    fixtures: str | Path | None = None,
    static_dir: str | Path | None = None,
) -> FastAPI:
    db_path = db_path or os.environ.get("REVIEW_CONSOLE_DB", ":memory:")
    store = Store(db_path)
    fixtures = fixtures if fixtures is not None else os.environ.get("REVIEW_CONSOLE_FIXTURES")
    if fixtures and store.count() == 0:
        load_fixtures(store, Path(fixtures))
    static_dir = Path(static_dir or os.environ.get("REVIEW_CONSOLE_STATIC") or STATIC_DIR_DEFAULT)

    app = FastAPI(title="agent-run-review-console", version=__version__)
    app.state.store = store

    def run_or_404(run_id: str) -> Run:
        run = store.get(run_id)
        if run is None:
            raise HTTPException(404, f"run {run_id!r} not found")
        return run

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "version": __version__, "runs": store.count()}

    @app.get("/api/formats")
    def formats() -> dict[str, Any]:
        return {"formats": list(ingest.FORMATS), "heuristics": list(HEURISTICS)}

    @app.post("/api/runs", status_code=201, openapi_extra=UPLOAD_BODY)
    async def upload(
        request: Request,
        format: str | None = Query(None, alias="format"),
        name: str | None = None,
    ) -> dict[str, Any]:
        # Only a multipart body is a form. curl labels any --data-binary body as
        # urlencoded, so every other content type is taken as the trace itself.
        if request.headers.get("content-type", "").startswith("multipart/form-data"):
            file = (await request.form()).get("file")
            if not isinstance(file, UploadFile):
                raise HTTPException(400, "the form has no 'file' field")
            text = (await file.read()).decode("utf-8", errors="replace")
            name = name or (Path(file.filename).stem if file.filename else None)
        else:
            text = (await request.body()).decode("utf-8", errors="replace")
        try:
            run = ingest.load(text, fmt=format, name=name)
        except (ValueError, KeyError, TypeError) as e:
            raise HTTPException(400, f"could not parse trace: {e}") from e
        if not run.steps:
            raise HTTPException(400, "trace has no steps")
        store.put(run)
        return {**run.summary(), "failures": find_failures(run)}

    @app.get("/api/runs")
    def list_runs() -> list[dict[str, Any]]:
        out = []
        for summary in store.list():
            run = store.get(summary["id"])
            summary["earliest_failure"] = find_failures(run)["earliest"] if run else None
            out.append(summary)
        return out

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        run = run_or_404(run_id)
        return {**run.to_dict(), "failures": find_failures(run)}

    @app.get("/api/runs/{run_id}/steps")
    def get_steps(run_id: str, kind: str | None = None) -> list[dict[str, Any]]:
        run = run_or_404(run_id)
        return [s.to_dict() for s in run.steps if kind is None or s.kind == kind]

    @app.get("/api/runs/{run_id}/steps/{index}")
    def get_step(run_id: str, index: int) -> dict[str, Any]:
        run = run_or_404(run_id)
        if index < 0 or index >= len(run.steps):
            raise HTTPException(404, f"step {index} out of range")
        return run.steps[index].to_dict()

    @app.get("/api/runs/{run_id}/failures")
    def get_failures(run_id: str) -> dict[str, Any]:
        return find_failures(run_or_404(run_id))

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete_run(run_id: str) -> None:
        if not store.delete(run_id):
            raise HTTPException(404, f"run {run_id!r} not found")

    @app.get("/api/compare")
    def compare(a: str, b: str) -> dict[str, Any]:
        ra, rb = run_or_404(a), run_or_404(b)
        out = align(ra, rb)
        out["a_failures"] = find_failures(ra)
        out["b_failures"] = find_failures(rb)
        return out

    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            candidate = static_dir / path
            if path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

    return app
