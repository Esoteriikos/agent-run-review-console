"""SQLite storage. One table of runs stored whole as JSON, one of steps for listing."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .model import Run

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    task TEXT NOT NULL,
    source_format TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    step_count INTEGER NOT NULL,
    started_at INTEGER NOT NULL,
    ended_at INTEGER NOT NULL,
    tokens_in INTEGER NOT NULL,
    tokens_out INTEGER NOT NULL,
    error_count INTEGER NOT NULL,
    json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS steps (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    ended_at INTEGER NOT NULL,
    status TEXT NOT NULL,
    tokens_in INTEGER NOT NULL,
    tokens_out INTEGER NOT NULL,
    PRIMARY KEY (run_id, idx)
);
"""


class Store:
    """One connection shared by all request threads, so every use of it holds the lock.

    Without the lock, two threads running the same statement can read each other's rows.
    """

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def put(self, run: Run) -> None:
        s = run.summary()
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM runs WHERE id = ?", (run.id,))
            self.conn.execute(
                """INSERT INTO runs (id, name, task, source_format, created_at, step_count,
                   started_at, ended_at, tokens_in, tokens_out, error_count, json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    run.id,
                    run.name,
                    run.task,
                    run.source_format,
                    int(time.time() * 1000),
                    s["step_count"],
                    s["started_at"],
                    s["ended_at"],
                    s["tokens_in"],
                    s["tokens_out"],
                    s["error_count"],
                    run.to_json(),
                ),
            )
            self.conn.executemany(
                """INSERT INTO steps (run_id, idx, kind, name, started_at, ended_at, status,
                   tokens_in, tokens_out) VALUES (?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        run.id,
                        st.index,
                        st.kind,
                        st.name,
                        st.started_at,
                        st.ended_at,
                        st.status,
                        st.tokens_in,
                        st.tokens_out,
                    )
                    for st in run.steps
                ],
            )

    def get(self, run_id: str) -> Run | None:
        with self.lock:
            row = self.conn.execute("SELECT json FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return Run.from_dict(json.loads(row["json"]))

    def delete(self, run_id: str) -> bool:
        with self.lock, self.conn:
            cur = self.conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        return cur.rowcount > 0

    def list(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.conn.execute(
                """SELECT id, name, task, source_format, created_at, step_count, started_at,
                   ended_at, tokens_in, tokens_out, error_count
                   FROM runs ORDER BY created_at DESC, id"""
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["duration_ms"] = max(0, d["ended_at"] - d["started_at"])
            out.append(d)
        return out

    def count(self) -> int:
        with self.lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0])
