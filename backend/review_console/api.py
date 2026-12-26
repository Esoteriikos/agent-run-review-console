"""FastAPI service: upload, list, fetch, find failures, compare."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile

from . import __version__, ingest
from .compare import align
from .rules import RULES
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

# About 100,000 steps of ordinary size. The whole body is held in memory while it is read.
MAX_UPLOAD_MB = 100
MAX_STEPS = 200_000
PAGE = 1000

FIXTURE_DIR_DEFAULT = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "runs"
STATIC_DIR_DEFAULT = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class AsciiJSON(JSONResponse):
    """Escapes everything outside ASCII, so text cut in half inside a character still sends."""

    def render(self, content: Any) -> bytes:
        return json.dumps(content, allow_nan=False, separators=(",", ":")).encode()


async def read_body(request: Request, limit: int) -> bytes:
    """The body, given up on as soon as it is larger than ``limit`` bytes."""
    parts, size = [], 0
    async for part in request.stream():
        size += len(part)
        if size > limit:
            raise too_large(limit)
        parts.append(part)
    return b"".join(parts)


def too_large(limit: int) -> HTTPException:
    return HTTPException(413, f"the upload is larger than {limit / 1e6:g} MB")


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
    max_upload_mb: float | None = None,
    max_steps: int | None = None,
) -> FastAPI:
    db_path = db_path or os.environ.get("REVIEW_CONSOLE_DB", ":memory:")
    store = Store(db_path)
    fixtures = fixtures if fixtures is not None else os.environ.get("REVIEW_CONSOLE_FIXTURES")
    if fixtures and store.count() == 0:
        load_fixtures(store, Path(fixtures))
    static_dir = Path(static_dir or os.environ.get("REVIEW_CONSOLE_STATIC") or STATIC_DIR_DEFAULT)

    max_mb = max_upload_mb or float(os.environ.get("REVIEW_CONSOLE_MAX_UPLOAD_MB", MAX_UPLOAD_MB))
    max_bytes = int(max_mb * 1e6)
    max_steps = max_steps or int(os.environ.get("REVIEW_CONSOLE_MAX_STEPS", MAX_STEPS))

    app = FastAPI(
        title="agent-run-review-console",
        version=__version__,
        default_response_class=AsciiJSON,
    )
    app.state.store = store

    def summary_or_404(run_id: str) -> dict[str, Any]:
        found = store.summary(run_id)
        if found is None:
            raise HTTPException(404, f"run {run_id!r} not found")
        return found

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "version": __version__, "runs": store.count()}

    @app.get("/api/formats")
    def formats() -> dict[str, Any]:
        return {"formats": list(ingest.FORMATS), "rules": list(RULES)}

    @app.post("/api/runs", status_code=201, openapi_extra=UPLOAD_BODY)
    async def upload(
        request: Request,
        format: str | None = Query(None, alias="format"),
        name: str | None = None,
    ) -> dict[str, Any]:
        # Only a multipart body is a form. curl labels any --data-binary body as
        # urlencoded, so every other content type is taken as the trace itself.
        if request.headers.get("content-type", "").startswith("multipart/form-data"):
            # The form parser reads to the end, so the declared size has to be right.
            declared = request.headers.get("content-length", "")
            if not declared.isdigit():
                raise HTTPException(411, "send the form with a Content-Length")
            if int(declared) > max_bytes:
                raise too_large(max_bytes)
            file = (await request.form()).get("file")
            if not isinstance(file, UploadFile):
                raise HTTPException(400, "the form has no 'file' field")
            body = await file.read()
            name = name or (Path(file.filename).stem if file.filename else None)
        else:
            body = await read_body(request, max_bytes)

        def ingest_and_store() -> dict[str, Any]:
            text = body.decode("utf-8-sig", errors="replace")
            run = ingest.load(text, fmt=format, name=name, max_steps=max_steps)
            return {**run.summary(), "failures": store.put(run)}

        # Off the event loop, so a long run does not hold up other requests.
        try:
            return await run_in_threadpool(ingest_and_store)
        except ingest.TooManySteps as e:
            raise HTTPException(413, str(e)) from e
        except ingest.TraceError as e:
            raise HTTPException(400, f"could not parse trace: {e}") from e

    @app.get("/api/runs")
    def list_runs() -> list[dict[str, Any]]:
        out = store.list()
        for summary in out:
            summary["failure"] = summary.pop("failures")["jump"]
        return out

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        """The run and an outline of its steps. Their content comes from ``/steps``."""
        return {**summary_or_404(run_id), "steps": store.outline(run_id)}

    @app.get("/api/runs/{run_id}/steps")
    def get_steps(
        run_id: str,
        kind: str | None = None,
        offset: int = Query(0, ge=0, description="first step number"),
        limit: int = Query(PAGE, ge=1, le=PAGE),
    ) -> list[dict[str, Any]]:
        summary_or_404(run_id)
        return store.steps(run_id, kind=kind, offset=offset, limit=limit)

    @app.get("/api/runs/{run_id}/steps/{index}")
    def get_step(run_id: str, index: int) -> dict[str, Any]:
        summary_or_404(run_id)
        step = store.step(run_id, index) if 0 <= index < max_steps else None
        if step is None:
            raise HTTPException(404, f"step {index} out of range")
        return step

    @app.get("/api/runs/{run_id}/failures")
    def get_failures(run_id: str) -> dict[str, Any]:
        return summary_or_404(run_id)["failures"]

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete_run(run_id: str) -> None:
        if not store.delete(run_id):
            raise HTTPException(404, f"run {run_id!r} not found")

    @app.get("/api/compare")
    def compare(a: str, b: str) -> dict[str, Any]:
        sa, sb = summary_or_404(a), summary_or_404(b)
        return {
            "a": sa,
            "b": sb,
            "a_failures": sa.pop("failures"),
            "b_failures": sb.pop("failures"),
            **align(store.signatures(a), store.signatures(b)),
        }

    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            candidate = static_dir / path
            if path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

    return app
