from review_console.model import FileChange, Run, Step, parse_time_ms, text_of


def test_parse_time_accepts_seconds_millis_nanos_and_iso():
    assert parse_time_ms(1_700_000_000) == 1_700_000_000_000
    assert parse_time_ms(1_700_000_000_123) == 1_700_000_000_123
    assert parse_time_ms(1_700_000_000_123_000_000) == 1_700_000_000_123
    assert parse_time_ms("1700000000.5") == 1_700_000_000_500
    assert parse_time_ms("2023-11-14T22:13:20Z") == 1_700_000_000_000
    assert parse_time_ms("2023-11-14T22:13:20+00:00") == 1_700_000_000_000
    assert parse_time_ms("2023-11-14T22:13:20") == 1_700_000_000_000  # naive means UTC
    assert parse_time_ms(None) == 0
    assert parse_time_ms("") == 0


def test_text_of_flattens_nested_values():
    assert text_of({"a": [1, "two", {"b": None}]}) == "a 1 two b "
    assert text_of("x") == "x"
    assert text_of(None) == ""


def test_run_round_trips_through_dict():
    run = Run(
        id="r1",
        name="n",
        task="do a thing",
        source_format="jsonl",
        steps=[
            Step(0, "model_call", "m", 10, 20, output="hi", tokens_in=3, tokens_out=1),
            Step(
                1,
                "tool_call",
                "edit_file",
                25,
                26,
                input={"path": "a.py"},
                files=[FileChange("a.py", "x", "y")],
            ),
            Step(2, "tool_result", "edit_file", 26, 30, status="error", error="boom"),
        ],
        metadata={"k": "v"},
    )
    d = run.to_dict()
    assert d["duration_ms"] == 20
    assert d["tokens_in"] == 3
    assert d["error_count"] == 1
    assert d["steps"][0]["duration_ms"] == 10
    back = Run.from_dict(d)
    assert back.to_dict() == d
    assert back.steps[1].files[0].after == "y"
