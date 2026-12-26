"""The baseline the rules are compared with."""

import sys

import pytest

from review_console.model import Run, Step
from review_console.words import distinctive_words
from tests.conftest import ROOT, fixture_names, load_fixture

sys.path.insert(0, str(ROOT / "study"))

from simple_rules import (  # noqa: E402
    find_failures,
    first_error,
    ignored_result,
    retry_loop,
    task_drift,
)


@pytest.mark.parametrize("name", fixture_names())
def test_planted_failure_is_the_earliest_finding(name, manifest):
    entry = next(r for r in manifest["runs"] if r["file"] == name)
    result = find_failures(load_fixture(name))
    if entry["planted"] is None:
        assert result["findings"] == []
        assert result["earliest"] is None
    else:
        assert result["earliest"]["heuristic"] == entry["planted"]["heuristic"]
        assert result["earliest"]["step_index"] == entry["planted"]["step_index"]


@pytest.mark.parametrize("name", fixture_names())
def test_only_the_planted_heuristic_fires(name, manifest):
    entry = next(r for r in manifest["runs"] if r["file"] == name)
    fired = {f["heuristic"] for f in find_failures(load_fixture(name))["findings"]}
    assert fired == ({entry["planted"]["heuristic"]} if entry["planted"] else set())


def mk(steps: list[tuple], task: str = "fix the parser in lexer.py and add tests") -> Run:
    out = []
    t = 0
    for i, s in enumerate(steps):
        kind, name = s[0], s[1]
        extra = s[2] if len(s) > 2 else {}
        out.append(Step(i, kind, name, t, t + 10, **extra))
        t += 20
    return Run("r", "r", task, "jsonl", out)


def test_first_error_returns_none_when_clean():
    assert first_error(mk([("model_call", "m", {"output": "ok"})])) is None


def test_retry_loop_needs_three_identical_calls_or_two_after_error():
    two_ok = mk(
        [
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "fine"}),
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "fine"}),
        ]
    )
    assert retry_loop(two_ok) is None
    three = mk(
        [
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "fine"}),
            ("model_call", "m", {"output": "again"}),
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "fine"}),
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "fine"}),
        ]
    )
    f = retry_loop(three)
    assert f is not None and f.step_index == 0 and f.end_index == 5 and f.related == [0, 3, 5]
    two_after_error = mk(
        [
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "Error: nope", "status": "error"}),
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "Error: nope", "status": "error"}),
        ]
    )
    f = retry_loop(two_after_error)
    assert f is not None and f.step_index == 0 and "after an error" in f.reason
    different_args = mk(
        [
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "x"}),
            ("tool_call", "t", {"input": {"a": 2}}),
            ("tool_result", "t", {"output": "x"}),
            ("tool_call", "t", {"input": {"a": 3}}),
            ("tool_result", "t", {"output": "x"}),
        ]
    )
    assert retry_loop(different_args) is None


def test_ignored_result_fires_only_when_model_neither_mentions_nor_acknowledges():
    ignored = mk(
        [
            ("tool_call", "read", {"input": {"path": "settings.yaml"}}),
            ("tool_result", "read", {"output": "Error: permission denied opening settings.yaml"}),
            ("model_call", "m", {"output": "Great, moving on to the lexer tokens now."}),
        ]
    )
    f = ignored_result(ignored)
    assert f is not None and f.step_index == 1 and f.related == [2]

    acknowledged = mk(
        [
            ("tool_call", "read", {"input": {"path": "settings.yaml"}}),
            ("tool_result", "read", {"output": "Error: permission denied opening settings.yaml"}),
            ("model_call", "m", {"output": "That failed, so I will try another path."}),
        ]
    )
    assert ignored_result(acknowledged) is None

    mentioned = mk(
        [
            ("tool_call", "read", {"input": {"path": "settings.yaml"}}),
            ("tool_result", "read", {"output": "Error: permission denied opening settings.yaml"}),
            ("model_call", "m", {"output": "settings.yaml needs a permission change first."}),
        ]
    )
    assert ignored_result(mentioned) is None

    not_an_error = mk(
        [
            ("tool_call", "read", {"input": {"path": "settings.yaml"}}),
            ("tool_result", "read", {"output": "debug: true\nport: 8080"}),
            ("model_call", "m", {"output": "Great, moving on to the lexer tokens now."}),
        ]
    )
    assert ignored_result(not_an_error) is None


def test_task_drift_needs_two_off_task_outputs_after_an_on_task_one():
    on = "Reading lexer.py to understand the parser before adding tests for the tokens."
    off1 = (
        "Switching the logging formatter to coloured output and tidying the console banner strings."
    )
    off2 = (
        "Migrating the documentation theme to the sidebar layout and renaming navigation entries."
    )
    drifted = mk(
        [
            ("model_call", "m", {"output": on}),
            ("model_call", "m", {"output": off1}),
            ("model_call", "m", {"output": off2}),
        ]
    )
    f = task_drift(drifted)
    assert f is not None and f.step_index == 1 and f.related == [2]

    one_off = mk(
        [
            ("model_call", "m", {"output": on}),
            ("model_call", "m", {"output": off1}),
            ("model_call", "m", {"output": on}),
        ]
    )
    assert task_drift(one_off) is None

    never_on = mk([("model_call", "m", {"output": off1}), ("model_call", "m", {"output": off2})])
    assert task_drift(never_on) is None

    short_task = mk(
        [
            ("model_call", "m", {"output": on}),
            ("model_call", "m", {"output": off1}),
            ("model_call", "m", {"output": off2}),
        ],
        task="fix",
    )
    assert task_drift(short_task) is None


def test_distinctive_words_drops_stopwords_and_short_words():
    words = distinctive_words("The quick fix: read billing/webhooks.py and retry with backoff")
    assert "billing/webhooks.py" in words and "backoff" in words
    assert "the" not in words and "and" not in words and "fix" not in words


def test_find_failures_orders_by_step_then_heuristic():
    run = mk(
        [
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "Error: nope", "status": "error"}),
            ("tool_call", "t", {"input": {"a": 1}}),
            ("tool_result", "t", {"output": "Error: nope", "status": "error"}),
        ]
    )
    res = find_failures(run)
    assert [f["heuristic"] for f in res["findings"]] == ["retry_loop", "first_error"]
    assert res["earliest"]["heuristic"] == "retry_loop" and res["earliest"]["step_index"] == 0
