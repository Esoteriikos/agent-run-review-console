# Timed session with two readers

How many seconds does a person need to find the step where a run went wrong, in
the raw file and in the console? `study/timed_session.py` runs the session and
keeps the time. It needs two people, about 20 minutes each.

## Who can be a reader

- Reads JSON and has looked at agent logs before.
- Has not worked on this repository and has not seen its sample runs. File names
  and `manifest.json` give the answers away.
- Works alone, without a language model.

## Before the first reader

1. Start the console and leave it running:

   ```
   ./run.ps1        # Windows; ./run.sh on Linux and macOS
   ```

2. Check that <http://127.0.0.1:8000> opens. A second window for the terminal
   should fit next to the browser.
3. Let the reader open one run that is not part of the session, `01-clean-jsonl`,
   and try the timeline, the step list and the inspector for two minutes.
4. Read this out: "You will see nine runs. Each has one step where it first went
   wrong: an error, a tool result that was ignored, the same call in a loop, or
   work that has nothing to do with the task. Find that step. In the console,
   answer with the step number. In a raw file, copy any timestamp of the step.
   Answer when you are fairly sure. You get no feedback until the end."

## The session

```
uv run --project backend python study/timed_session.py --reader A
```

The second person uses `--reader B`. The script

- shows the runs in random order under neutral names;
- gives A half of the runs raw and half in the console, and B the opposite, so
  every run is read both ways and nobody sees a run twice;
- starts the clock when the run opens and stops it at an answer it can read;
- counts an answer as right when it names the known step or the model call that
  caused it;
- writes `results/timed-session-A.json` or `results/timed-session-B.json`.

Searching in the browser or in an editor is allowed for raw files. Do not help
during a run. If a reader is interrupted, stop with Ctrl+C and start again: an
unfinished session writes nothing.

## Afterwards

1. Copy the two medians each reader's script prints into the README table
   "Seconds for a person to find the step", with the number of right answers.
2. Commit both JSON files. They hold no names, only the letter.
3. Remove the open line for this session from `PLAN.md` under `## Status`.

Nine runs and two people show whether the difference is large. They do not
support a precise figure, so report the medians and every single time, not a
percentage.
