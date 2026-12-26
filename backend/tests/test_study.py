import json
import sys

import pytest

from review_console.model import Run
from tests.conftest import ROOT, fixture_names, load_fixture

sys.path.insert(0, str(ROOT / "study"))

import reading_cost  # noqa: E402
import rule_accuracy  # noqa: E402
import timed_session  # noqa: E402
import traces  # noqa: E402


@pytest.mark.parametrize("name", fixture_names())
def test_reading_cost_is_bounded_by_the_file(name, manifest):
    entry = next(r for r in manifest["runs"] if r["file"] == name)
    if entry["planted"] is None:
        pytest.skip("no bad step to look for")
    row = reading_cost.measure(entry)
    assert 0 < row["console_chars"] < row["raw_file_chars"]
    assert 0 < row["top_to_bottom_chars"] <= row["raw_file_chars"]
    if not row["search_finds_step"]:
        assert row["search_then_read_chars"] >= row["top_to_bottom_chars"]


def test_answers_are_step_numbers_or_timestamps():
    run = load_fixture("02-first-error-otel.json")
    step = run.steps[32]
    assert timed_session.steps_meant("32", run) == {32}
    assert 32 in timed_session.steps_meant(f'"{step.ended_at * 1_000_000}",', run)
    assert timed_session.steps_meant("no idea", run) == set()
    assert timed_session.steps_meant("9999", run) == set()


def test_a_timed_answer_may_name_the_cause_or_the_step_that_shows_it():
    run = load_fixture("02-first-error-otel.json")
    assert timed_session.accepted(run, 32) == {30, 32}
    assert timed_session.accepted(run, 5) == {5}


def row(first, hits, *, models=(0, 2, 4, 6), steps=8):
    return {
        "first": first,
        "models": list(models),
        "author": [max(m for m in models if m <= i) for i in range(steps)],
        "hits": hits,
    }


def test_scores_count_silence_as_a_miss_and_near_as_one_model_call():
    rows = [row([2], {}), row([2], {}), row([2], {}), row([2], {}), row([], {})]
    named = iter([2, 5, 6, None])
    got = rule_accuracy.score(rows, lambda r: next(named))
    assert got == {"runs": 4, "named": 0.75, "exact": 0.25, "near": 0.5}


def test_weights_start_at_chance_and_move_with_the_evidence():
    rows = [row([2], {"failed_action": [2, 3]}) for _ in range(6)]
    rows += [row([4], {"failed_action": [2, 3], "task_drift": [0, 0]})] * 2
    weights = rule_accuracy.fit(rows)
    assert weights["failed_action"] == pytest.approx((6 + 0.48) / 12, abs=1e-3)
    assert weights["task_drift"] == pytest.approx(0.48 / 6, abs=1e-3)
    assert weights["empty_result"] == rule_accuracy.PRIOR


def test_leaving_a_rule_out_changes_the_named_step():
    r = row([2], {"never_used_tools": [2, 2], "task_drift": [4, 4]})
    weights = {n: 0.1 for n in rule_accuracy.RULES} | {"never_used_tools": 0.6}
    assert rule_accuracy.top(r, weights) == 2
    assert rule_accuracy.top(r, weights, "never_used_tools") == 4


def test_the_split_keeps_one_task_together_and_opened_traces_in_dev():
    def labelled(dataset, id, task):
        run = Run("r", "r", task, "jsonl")
        none = frozenset()
        return traces.Labelled(dataset, id, run, none, none, none, "")

    a = labelled("trail-gaia", "a", "How many  moa species?")
    b = labelled("whowhen-auto", "b", "how many moa species?")
    assert a.split == b.split
    assert labelled("whowhen-auto", "1", "any task").split == "dev"


def test_the_shipped_weights_are_the_ones_the_recorded_rows_give():
    doc = json.loads((ROOT / "results" / "rule-accuracy.json").read_text(encoding="utf-8"))
    dev = [r for r in doc["rows"] if r["split"] == "dev" and r["first"]]
    assert rule_accuracy.fit(dev) == rule_accuracy.WEIGHTS
    assert not {(r["dataset"], r["id"]) for r in dev} & {
        (r["dataset"], r["id"]) for r in doc["rows"] if r["split"] == "heldout"
    }
