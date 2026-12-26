"""Time the console on long runs, over HTTP and in a browser.

    uv run --project backend python study/load.py --out results/long-runs.json

Starts a server, uploads runs from ``long_runs.py`` and times what a person waits
for. ``--root`` measures another checkout of this repository in the same way.
``--page`` also times the page, and needs a built frontend and Playwright.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from long_runs import lines

HERE = Path(__file__).resolve().parents[1]
GIVE_UP = 180  # seconds for one request


def cpu() -> str:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8")
        return next(x.split(":", 1)[1].strip() for x in text.splitlines() if "model name" in x)
    except (OSError, StopIteration):
        return platform.processor()


def peak_memory_mb(pid: int) -> float | None:
    """The most memory the server has held, where the system tells (Linux)."""
    try:
        text = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    except OSError:
        return None
    return round(int(next(x for x in text.splitlines() if "VmHWM" in x).split()[1]) / 1024)


class Server:
    def __init__(self, root: Path, db: Path) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        # The interpreter that runs this script, so both versions use the same packages.
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "--factory", "review_console.api:create_app"]
            + ["--port", str(port), "--log-level", "warning"],
            cwd=root / "backend",
            env={
                **os.environ,
                "PYTHONPATH": str(root / "backend"),
                "REVIEW_CONSOLE_DB": str(db),
                "REVIEW_CONSOLE_FIXTURES": "",
                "REVIEW_CONSOLE_STATIC": str(root / "frontend" / "dist"),
            },
        )
        for _ in range(100):
            try:
                self.call("/api/health")
                return
            except OSError:
                time.sleep(0.1)
        raise SystemExit("the server did not start")

    def call(self, path: str, body: bytes | None = None) -> tuple[float, bytes]:
        start = time.perf_counter()
        request = urllib.request.Request(self.url + path, data=body)
        with urllib.request.urlopen(request, timeout=GIVE_UP) as r:
            data = r.read()
        return time.perf_counter() - start, data

    def stop(self) -> None:
        if os.name == "nt":  # python.exe in a venv only starts the real one
            tree = ["taskkill", "/PID", str(self.process.pid), "/T", "/F"]
            subprocess.run(tree, capture_output=True, check=False)
        else:
            self.process.terminate()
        self.process.wait(10)


def median_time(server: Server, path: str, repeat: int) -> tuple[float | None, bytes]:
    times, data = [], b""
    for _ in range(repeat):
        try:
            seconds, data = server.call(path)
        except TimeoutError:
            return None, b""
        times.append(seconds)
        if seconds > 10:
            break
    return round(statistics.median(times), 3), data


def page_times(server: Server, run_id: str, other: str | None) -> dict[str, Any]:
    script = HERE / "frontend" / "scripts" / "long-run.mjs"
    done = subprocess.run(
        [shutil.which("node") or "node", str(script), server.url, run_id, other or ""],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        print(done.stderr, file=sys.stderr)
        return {"failed": next((x for x in done.stderr.splitlines() if "Error" in x), "")}
    return json.loads(done.stdout)


def measure(root: Path, steps: int, page: bool, compare: bool) -> dict[str, Any]:
    folder = HERE / "data" / "load"
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / f"{os.getpid()}-{steps}.sqlite"
    server = Server(root, db)
    try:
        uploads, ids, size = [], [], 0
        for seed, vary in ((0, 0.0), (1, 0.1), (2, 0.1)):
            body = "\n".join(lines(steps, seed, vary)).encode()
            size = len(body)
            seconds, data = server.call("/api/runs", body)
            uploads.append(seconds)
            ids.append(json.loads(data)["id"])
        run = f"/api/runs/{ids[0]}"
        out: dict[str, Any] = {
            "steps": steps,
            "upload_mb": round(size / 1e6, 1),
            "upload_s": round(statistics.median(uploads), 3),
        }
        out["list_s"], _ = median_time(server, "/api/runs", 5)
        out["open_s"], data = median_time(server, run, 5)
        out["open_mb"] = round(len(data) / 1e6, 1)
        out["step_s"], _ = median_time(server, f"{run}/steps/{steps // 2}", 5)
        if compare:
            out["compare_s"], _ = median_time(server, f"/api/compare?a={ids[0]}&b={ids[1]}", 3)
        out["server_peak_mb"] = peak_memory_mb(server.process.pid)
        if page:
            out["page"] = page_times(server, ids[0], ids[1] if compare else None)
        return out
    finally:
        server.stop()
        db.unlink(missing_ok=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--steps", type=int, nargs="+", default=[1_000, 10_000, 50_000, 100_000])
    p.add_argument("--root", type=Path, default=HERE)
    p.add_argument("--label", default="this version")
    p.add_argument("--page", action="store_true")
    p.add_argument("--no-compare-above", type=int, default=10**9, metavar="STEPS")
    p.add_argument("--out", type=Path, help="JSON file; another label's rows in it are kept")
    args = p.parse_args()
    rows = []
    for steps in args.steps:
        row = measure(args.root.resolve(), steps, args.page, steps <= args.no_compare_above)
        print(json.dumps(row), flush=True)
        rows.append(row)
    if args.out:
        doc = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else {}
        doc["machine"] = {
            "cpu": cpu(),
            "cores": os.cpu_count(),
            "system": f"{platform.system()} {platform.release()}",
            "python": platform.python_version(),
        }
        doc.setdefault("runs", {})[args.label] = rows
        args.out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
