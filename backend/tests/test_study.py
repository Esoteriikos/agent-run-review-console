import sys

import pytest

from tests.conftest import ROOT, fixture_names, load_fixture

sys.path.insert(0, str(ROOT / "study"))

import reading_cost  # noqa: E402
import timed_session  # noqa: E402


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
