"""SQLite storage that never has to load a whole run to show a part of it.

A run is one row with its summary and its findings. Every step is a row with the
columns the timeline draws, its content as JSON, and a digest of the content that
the comparison uses. The findings are worked out once, when a run is stored, and
again if the rules have changed since.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .model import Run, Step
from .rules import FINGERPRINT, find_failures

SCHEMA_VERSION = 2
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
    metadata TEXT NOT NULL,
    failures TEXT NOT NULL,
    rules TEXT NOT NULL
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
    digest BLOB NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (run_id, idx)
) WITHOUT ROWID;
"""

SUMMARY = """id, name, task, source_format, created_at, step_count, started_at, ended_at,
             tokens_in, tokens_out, error_count, metadata, failures, rules"""
OUTLINE = "idx, kind, name, started_at, ended_at, status, tokens_in, tokens_out"


def digest(step: Step) -> bytes:
    """Equal for two steps that did the same thing.

    A model call's input is left out: it carries the whole conversation, so one
    early difference would mark every later model call as changed.
    """
    seen = [step.status, step.output, step.input if step.kind == "tool_call" else None]
    text = json.dumps(seen, sort_keys=True, default=str)
    return hashlib.blake2b(text.encode(), digest_size=12).digest()


def _content(step: Step) -> str:
    full = step.to_dict()
    for column in step.outline():
        del full[column]
    return json.dumps(full)


def _outline(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["index"] = d.pop("idx")
    d["duration_ms"] = max(0, d["ended_at"] - d["started_at"])
    return d


class Store:
    """One connection shared by all request threads, so every use of it holds the lock.

    Without the lock, two threads running the same statement can read each other's rows.
    Work that does not touch the database is done outside it.
    """

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        old = self._runs_from_version_1()
        self.conn.executescript(SCHEMA)
        self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        for run, created_at in old:
            self.put(run, created_at=created_at)

    def _runs_from_version_1(self) -> list[tuple[Run, int]]:
        """The first schema kept a whole run in one JSON column. Read those and drop the tables."""
        columns = {r["name"] for r in self.conn.execute("PRAGMA table_info(runs)")}
        if "json" not in columns:
            return []
        rows = self.conn.execute("SELECT json, created_at FROM runs").fetchall()
        runs = [(Run.from_dict(json.loads(r["json"])), r["created_at"]) for r in rows]
        self.conn.executescript("DROP TABLE steps; DROP TABLE runs;")
        return runs

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def put(self, run: Run, *, created_at: int | None = None) -> dict[str, Any]:
        """Store a run and return its findings."""
        failures = find_failures(run)
        s = run.summary()
        row = (
            run.id,
            run.name,
            run.task,
            run.source_format,
            created_at or int(time.time() * 1000),
            s["step_count"],
            s["started_at"],
            s["ended_at"],
            s["tokens_in"],
            s["tokens_out"],
            s["error_count"],
            json.dumps(run.metadata),
            json.dumps(failures),
            FINGERPRINT,
        )
        steps = [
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
                digest(st),
                _content(st),
            )
            for st in run.steps
        ]
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM runs WHERE id = ?", (run.id,))
            self.conn.execute(f"INSERT INTO runs VALUES ({','.join('?' * len(row))})", row)
            self.conn.executemany("INSERT INTO steps VALUES (?,?,?,?,?,?,?,?,?,?,?)", steps)
        return failures

    def _summary(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["duration_ms"] = max(0, d["ended_at"] - d["started_at"])
        d["metadata"] = json.loads(d["metadata"])
        d["failures"] = json.loads(d["failures"])
        if d.pop("rules") != FINGERPRINT:
            run = self.get(d["id"])
            if run is not None:
                d["failures"] = find_failures(run)
                with self.lock, self.conn:
                    self.conn.execute(
                        "UPDATE runs SET failures = ?, rules = ? WHERE id = ?",
                        (json.dumps(d["failures"]), FINGERPRINT, d["id"]),
                    )
        return d

    def summary(self, run_id: str) -> dict[str, Any] | None:
        """The run without its steps, with its findings."""
        with self.lock:
            row = self.conn.execute(
                f"SELECT {SUMMARY} FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
        return self._summary(row) if row else None

    def list(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.conn.execute(
                f"SELECT {SUMMARY} FROM runs ORDER BY created_at DESC, id"
            ).fetchall()
        return [self._summary(r) for r in rows]

    def outline(self, run_id: str) -> list[dict[str, Any]]:
        """Every step without its content."""
        with self.lock:
            rows = self.conn.execute(
                f"SELECT {OUTLINE} FROM steps WHERE run_id = ? ORDER BY idx", (run_id,)
            ).fetchall()
        return [_outline(r) for r in rows]

    def signatures(self, run_id: str) -> tuple[list[str], list[bytes]]:
        """What the comparison needs: what each step is, and a digest of what it did."""
        with self.lock:
            rows = self.conn.execute(
                "SELECT kind || ':' || name, digest FROM steps WHERE run_id = ? ORDER BY idx",
                (run_id,),
            ).fetchall()
        return [r[0] for r in rows], [r[1] for r in rows]

    def steps(
        self, run_id: str, *, kind: str | None = None, offset: int = 0, limit: int = -1
    ) -> list[dict[str, Any]]:
        """Steps with their content, from step number ``offset`` on."""
        with self.lock:
            rows = self.conn.execute(
                f"""SELECT {OUTLINE}, content FROM steps
                    WHERE run_id = ? AND idx >= ? AND (? IS NULL OR kind = ?)
                    ORDER BY idx LIMIT ?""",
                (run_id, offset, kind, kind, limit),
            ).fetchall()
        out = []
        for r in rows:
            d = _outline(r)
            out.append({**d, **json.loads(d.pop("content"))})
            del out[-1]["content"]
        return out

    def step(self, run_id: str, index: int) -> dict[str, Any] | None:
        found = self.steps(run_id, offset=index, limit=1)
        return found[0] if found and found[0]["index"] == index else None

    def get(self, run_id: str) -> Run | None:
        """The whole run. Only the rules need this."""
        with self.lock:
            row = self.conn.execute(
                "SELECT id, name, task, source_format, metadata FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
            steps = self.steps(run_id) if row else []
        if row is None:
            return None
        d = {**dict(row), "metadata": json.loads(row["metadata"]), "steps": steps}
        return Run.from_dict(d)

    def delete(self, run_id: str) -> bool:
        with self.lock, self.conn:
            cur = self.conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        return cur.rowcount > 0

    def count(self) -> int:
        with self.lock:
            return int(self.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0])
