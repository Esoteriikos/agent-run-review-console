"""Command line: serve the API, or normalise and inspect trace files without a server."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import ingest
from .heuristics import find_failures


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="review-console")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the API (and the built frontend when present)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument(
        "--db", default=None, help="SQLite path (default: env REVIEW_CONSOLE_DB or memory)"
    )
    s.add_argument(
        "--fixtures", default=None, help="directory of traces to load when the DB is empty"
    )
    s.add_argument("--static", default=None, help="built frontend directory")
    s.add_argument("--reload", action="store_true")

    i = sub.add_parser("inspect", help="normalise trace files and print summary and failures")
    i.add_argument("files", nargs="+")
    i.add_argument("--format", default=None)
    i.add_argument("--steps", action="store_true", help="also print every step")

    args = p.parse_args(argv)
    if args.cmd == "serve":
        import uvicorn

        from .api import create_app

        if args.reload:
            import os

            for k, v in (
                ("REVIEW_CONSOLE_DB", args.db),
                ("REVIEW_CONSOLE_FIXTURES", args.fixtures),
                ("REVIEW_CONSOLE_STATIC", args.static),
            ):
                if v:
                    os.environ[k] = str(v)
            uvicorn.run(
                "review_console.api:create_app",
                factory=True,
                host=args.host,
                port=args.port,
                reload=True,
            )
        else:
            app = create_app(db_path=args.db, fixtures=args.fixtures, static_dir=args.static)
            uvicorn.run(app, host=args.host, port=args.port)
        return 0

    rc = 0
    for f in args.files:
        path = Path(f)
        try:
            run = ingest.load(path.read_text(encoding="utf-8"), fmt=args.format, name=path.stem)
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"{f}: {e}", file=sys.stderr)
            rc = 1
            continue
        out = {**run.summary(), "failures": find_failures(run)}
        if args.steps:
            out["steps"] = [s.to_dict() for s in run.steps]
        print(json.dumps(out, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
