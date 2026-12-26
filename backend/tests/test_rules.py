import json

import pytest

from review_console.model import Run, Step
from review_console.rules import RULES, WEIGHTS, Trace, find_failures, first_hits, rank
from tests.conftest import fixture_names, load_fixture


def run_of(*steps: tuple, task: str = "count the lexer tokens in parser.py", **run) -> Run:
    """Steps as (kind, name, fields); one per second."""
    made = [
        Step(i, s[0], s[1], i * 1000, i * 1000, **(s[2] if len(s) > 2 else {}))
        for i, s in enumerate(steps)
    ]
    fields = {"source_format": "jsonl", **run}
    return Run("r", "r", task, steps=made, **fields)


def say(text: str, name: str = "m", **fields) -> tuple:
    return ("model_call", name, {"output": text, **fields})


def call(name: str, args: object = None, **fields) -> tuple:
    return ("tool_call", name, {"input": args, **fields})


def result(name: str, output: object, **fields) -> tuple:
    return ("tool_result", name, {"output": output, **fields})


def hits(rule: str, run: Run) -> list[tuple[int, int]]:
    return [(h.step_index, h.evidence_index) for h in RULES[rule](Trace(run))]


FAILED = {"status": "error", "error": "no such file"}


def test_a_failed_result_is_blamed_on_the_model_call_before_it():
    run = run_of(say("reading"), call("read", {"path": "x"}), result("read", None, **FAILED))
    assert hits("failed_action", run) == [(0, 2)]


def test_with_spans_the_parent_decides_who_is_to_blame():
    """A nested agent ran between the outer model call and the failure of its step."""

    def at(span: str, parent: str) -> dict:
        return {"attributes": {"span_id": span, "parent_id": parent}}

    run = run_of(
        say("outer", **at("m1", "step1")),
        say("inner", **at("m2", "nested")),
        ("error", "Step 1", {"status": "error", "error": "boom", **at("step1", "agent")}),
    )
    assert hits("failed_action", run) == [(0, 2)]


def test_named_not_called():
    tools = {"metadata": {"tools": {"search_agent": ["task"], "final_answer": ["answer"]}}}
    prints = "I will ask search_agent.\n```py\nprint('please search')\n```"
    calls = "I will ask search_agent.\n```py\nsearch_agent(task='x')\n```"
    assert hits("named_not_called", run_of(say(prints), **tools)) == [(0, 0)]
    assert hits("named_not_called", run_of(say(calls), **tools)) == []
    assert hits("named_not_called", run_of(say("I will ask search_agent."), **tools)) == []


def test_never_used_tools():
    tools = {"metadata": {"tools": {"web_search": ["query"], "final_answer": ["answer"]}}}
    plan, answer = say("1. search the web"), say("```py\nfinal_answer(4)\n```")
    assert hits("never_used_tools", run_of(plan, answer, **tools)) == [(1, 1)]
    searched = run_of(plan, call("web_search", {"query": "q"}), answer, **tools)
    assert hits("never_used_tools", searched) == []
    no_tools = run_of(plan, answer, metadata={"tools": {"final_answer": ["answer"]}})
    assert hits("never_used_tools", no_tools) == []


def test_never_used_tools_in_a_chat():
    chat = {"source_format": "agent_chat"}
    talk = [say("the brief", "A"), say("it is 4", "B"), say("TERMINATE", "C")]
    assert hits("never_used_tools", run_of(*talk, **chat)) == [(1, 1)]
    ran = result("Computer_terminal", "exitcode: 0 (ok)\n4")
    assert hits("never_used_tools", run_of(talk[0], ran, *talk[1:], **chat)) == []


def test_undeclared_argument():
    tools = {"metadata": {"tools": {"page_down": [], "open": ["url"]}}}
    run = run_of(say("scroll"), call("page_down", {"": ""}), call("open", {"url": "u"}), **tools)
    assert hits("undeclared_argument", run) == [(0, 1)]
    unknown_tool = run_of(say("go"), call("other", {"anything": 1}))
    assert hits("undeclared_argument", unknown_tool) == []


@pytest.mark.parametrize(
    ("text", "fires"),
    [
        ("Let's assume the price is 40.", True),
        ("prices = [1, 2]  # hypothetical", True),
        ("The assumption in the paper is stated on page 2.", False),
        ("The simulator starts in 3 seconds.", False),
    ],
)
def test_invented_data(text, fires):
    assert bool(hits("invented_data", run_of(say(text)))) is fires


def test_pages_read_aloud_and_private_notes_are_not_statements():
    page = "The viewport shows 20% of the page. We assume the usual conditions."
    run = run_of(say(page, "WebSurfer"), say("Let's assume it works", "Orchestrator (thought)"))
    assert hits("invented_data", run) == []


def test_the_step_before_a_complaint_is_blamed():
    run = run_of(say("print(rows)"), result("run", ""), say("The code did not return any rows."))
    assert hits("next_speaker_complains", run) == [(0, 2)]
    assert hits("next_speaker_complains", run_of(say("a"), say("The table has 4 rows."))) == []


@pytest.mark.parametrize(
    ("output", "fires"),
    [("[]", True), ("None", True), ("No results found", True), ("0.5", False), ("4 rows", False)],
)
def test_empty_result(output, fires):
    run = run_of(say("look"), call("query", {}), result("query", output))
    assert bool(hits("empty_result", run)) is fires


def test_off_target_page():
    ask = say("Find shipping prices from Hartford to Colombia", "Orchestrator (-> WebSurfer)")
    miss = run_of(ask, say("Laser microscopes for film thickness", "WebSurfer"))
    good = run_of(ask, say("Shipping prices from Hartford to Colombia: 40", "WebSurfer"))
    assert hits("off_target_page", miss) == [(1, 0)]
    assert hits("off_target_page", good) == []


def loop(*args: object, output: str = "fine") -> Run:
    steps = [s for a in args for s in (say("go on"), call("t", a), result("t", output))]
    return run_of(*steps)


def test_retry_loop():
    assert hits("retry_loop", loop({"a": 1}, {"a": 1}, {"a": 1})) == [(3, 1)]
    assert hits("retry_loop", loop({"a": 1}, {"a": 1})) == []
    assert hits("retry_loop", loop({"a": 1}, {"a": 1}, output="Error: nope")) == [(3, 1)]
    assert hits("retry_loop", loop({"a": 1}, {"a": 2}, {"a": 3})) == []


def test_retry_loop_with_one_changing_argument():
    words = "opening hours of the harkness memorial park cafe on wednesday evening"
    pages = [{"query": words, "page": f"page{n}"} for n in range(3)]
    assert hits("retry_loop", loop(*pages)) == [(3, 1)]


def test_another_call_in_between_ends_a_loop():
    test, edit = {"cmd": "pytest"}, {"cmd": "edit"}
    assert hits("retry_loop", loop(test, edit, test, edit, test)) == []


def test_ignored_result_blames_the_output_that_ignores_it():
    denied = result("read", "Error: permission denied opening settings.yaml")
    ignored = run_of(call("read"), denied, say("Great, moving on to the tokens."))
    noticed = run_of(call("read"), denied, say("That failed, trying another path."))
    assert hits("ignored_result", ignored) == [(2, 1)]
    assert hits("ignored_result", noticed) == []


def test_task_drift_needs_two_outputs_off_the_task():
    on = say("Reading parser.py to count lexer tokens")
    off = say("Migrating documentation theme sidebar layout navigation entries")
    assert hits("task_drift", run_of(on, off, off)) == [(1, 1)]
    assert hits("task_drift", run_of(on, off, on, off)) == []
    assert hits("task_drift", run_of(off, off)) == []


def test_a_step_named_by_two_rules_outranks_one_named_by_either():
    run = run_of(
        say("The code did not work."),
        say("Let's assume 4."),
        call("t"),
        result("t", None, **FAILED),
        say("done"),
    )
    trace, found = first_hits(run)
    assert set(found) == {"failed_action", "invented_data"}
    (step, score), *rest = rank(trace, found, WEIGHTS)
    a, b = WEIGHTS["failed_action"], WEIGHTS["invented_data"]
    assert step == 1 and not rest
    assert score == pytest.approx((1 - (1 - a) * (1 - b)) * 0.9)


def test_every_rule_has_a_weight():
    assert set(WEIGHTS) == set(RULES)
    assert all(0 < w < 1 for w in WEIGHTS.values())


@pytest.mark.parametrize("name", fixture_names())
def test_sample_runs_lead_to_the_known_step(name, manifest):
    entry = next(r for r in manifest["runs"] if r["file"] == name)
    found = find_failures(load_fixture(name))
    json.dumps(found)
    if entry["planted"] is None:
        assert found == {"findings": [], "jump": None}
        return
    jump = found["jump"]
    assert entry["planted"]["step_index"] in (jump["step_index"], jump["evidence_index"])
