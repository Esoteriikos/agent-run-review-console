import copy

from review_console.compare import align
from tests.conftest import load_fixture


def test_identical_runs_align_as_all_same():
    a = load_fixture("01-clean-jsonl.jsonl")
    res = align(a, a)
    assert res["counts"]["same"] == len(a.steps)
    assert res["counts"]["changed"] == 0 and res["counts"]["only_a"] == 0
    assert res["first_difference"] is None
    assert res["similarity"] == 1.0


def test_removed_and_changed_steps_are_marked():
    a = load_fixture("01-clean-jsonl.jsonl")
    b = copy.deepcopy(a)
    b.id = "b"
    del b.steps[5]  # drop one step
    b.steps[2].output = "something else"
    for i, s in enumerate(b.steps):
        s.index = i
    res = align(a, b)
    pairs = res["pairs"]
    assert res["counts"]["only_a"] == 1
    assert res["counts"]["changed"] >= 1
    assert res["first_difference"] == 2
    assert pairs[2] == {"a": 2, "b": 2, "match": "changed"}
    assert {"a": 5, "b": None, "match": "only_a"} in pairs
    # every step of both runs appears exactly once
    assert sorted(p["a"] for p in pairs if p["a"] is not None) == list(range(len(a.steps)))
    assert sorted(p["b"] for p in pairs if p["b"] is not None) == list(range(len(b.steps)))


def test_different_runs_still_align_common_prefix():
    a = load_fixture("05-retry-loop-jsonl.jsonl")
    b = load_fixture("09-task-drift-jsonl.jsonl")
    res = align(a, b)
    matches = {p["match"] for p in res["pairs"]}
    assert "same" in matches or "changed" in matches  # some steps line up
    assert "only_a" in matches or "only_b" in matches  # and some do not
    assert 0 < res["similarity"] < 1


def test_tool_calls_with_different_arguments_are_changed():
    a = load_fixture("01-clean-jsonl.jsonl")
    b = copy.deepcopy(a)
    call = next(s for s in b.steps if s.kind == "tool_call")
    call.input = {"path": "somewhere/else.py"}
    res = align(a, b)
    assert res["first_difference"] == call.index
    assert res["counts"]["changed"] == 1


def test_model_inputs_do_not_count_as_a_difference():
    a = load_fixture("01-clean-jsonl.jsonl")
    b = copy.deepcopy(a)
    for s in b.steps:
        if s.kind == "model_call":
            s.input = {"messages": "a longer conversation"}
    assert align(a, b)["first_difference"] is None
