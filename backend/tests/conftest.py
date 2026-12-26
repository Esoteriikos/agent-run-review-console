from __future__ import annotations

import json
from pathlib import Path

import pytest

from review_console import ingest
from review_console.model import Run

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
RUNS = FIXTURES / "runs"


@pytest.fixture(scope="session")
def manifest() -> dict:
    return json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))


def load_fixture(name: str) -> Run:
    path = RUNS / name
    return ingest.load(path.read_text(encoding="utf-8"), name=path.stem)


def fixture_names() -> list[str]:
    m = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    return [r["file"] for r in m["runs"]]
