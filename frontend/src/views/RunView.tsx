import { useEffect, useState } from "react";
import type { Run } from "../api";
import { api } from "../api";
import { fmtDuration, fmtTokens } from "../format";
import { navigate } from "../routes";
import { revealRow } from "../scroll";
import Timeline from "../components/Timeline";
import StepList from "../components/StepList";
import StepInspector from "../components/StepInspector";
import JumpToFailure from "../components/JumpToFailure";

export default function RunView({ id, initialStep }: { id: string; initialStep: number | null }) {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<number | null>(initialStep);

  useEffect(() => {
    setRun(null);
    api.getRun(id).then(setRun).catch((e: Error) => setError(e.message));
  }, [id]);

  useEffect(() => {
    setSelected(initialStep);
  }, [initialStep]);

  // Also runs on load, so a link with ?step=N lands on the row.
  useEffect(() => {
    if (run && selected !== null) revealRow(`step-row-${selected}`);
  }, [run, selected]);

  function select(index: number) {
    setSelected(index);
    navigate({ view: "run", id, step: index });
    revealRow(`step-row-${index}`); // jumping again to the selected step does not re-run the effect
  }

  if (error) return <p className="error-text">{error}</p>;
  if (!run) return <p className="muted">Loading…</p>;
  const step = selected !== null ? (run.steps[selected] ?? null) : null;

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <h1 data-testid="run-title">{run.name}</h1>
          <div className="muted">
            {run.source_format} · {run.step_count} steps · {fmtDuration(run.duration_ms)} ·{" "}
            {fmtTokens(run.tokens_in)} in / {fmtTokens(run.tokens_out)} out tokens
            {run.error_count ? ` · ${run.error_count} error steps` : ""}
          </div>
          {run.task && (
            <p style={{ margin: "6px 0 0", maxWidth: 900 }}>
              <span className="muted">task: </span>
              {run.task}
            </p>
          )}
        </div>
        <button onClick={() => navigate({ view: "list" })}>← all runs</button>
      </div>
      <div style={{ margin: "12px 0" }}>
        <JumpToFailure failures={run.failures} onJump={select} />
      </div>
      <Timeline steps={run.steps} selected={selected} onSelect={select} findings={run.failures.findings} />
      <div className="run-layout">
        <StepList
          steps={run.steps}
          selected={selected}
          onSelect={select}
          findings={run.failures.findings}
          startAt={run.started_at}
        />
        <StepInspector step={step} startAt={run.started_at} findings={run.failures.findings} onJump={select} />
      </div>
    </div>
  );
}
