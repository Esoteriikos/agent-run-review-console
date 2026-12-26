import type { Finding, Step } from "../api";
import { ruleLabel } from "../api";
import { fmtDuration, kindLabel, pretty } from "../format";
import FileDiff from "./FileDiff";

export interface StepInspectorProps {
  step: Step | null;
  startAt: number;
  findings?: Finding[];
  onJump?: (index: number) => void;
}

export default function StepInspector({ step, startAt, findings = [], onJump }: StepInspectorProps) {
  if (!step) {
    return (
      <div className="panel inspector" data-testid="inspector">
        <p className="muted">Select a step on the timeline or in the list.</p>
      </div>
    );
  }
  const stepsOf = (f: Finding) => [...new Set([f.step_index, f.evidence_index, ...f.related])];
  const mine = findings.filter((f) => stepsOf(f).includes(step.index));
  return (
    <div className="panel inspector" data-testid="inspector">
      <h2 style={{ marginTop: 0 }}>
        Step {step.index}: <span className={`badge kind-${step.kind}`}>{kindLabel(step.kind)}</span>{" "}
        <span className="mono">{step.name}</span>
        {step.status === "error" && <span className="badge error"> error</span>}
      </h2>
      {mine.map((f) => (
        <div key={f.rule} className="jump" data-testid="step-finding">
          <span className="badge finding">{ruleLabel(f)}</span>
          <span className="reason">{f.reason}</span>
          {onJump && stepsOf(f).length > 1 && (
            <span>
              also see:{" "}
              {stepsOf(f)
                .filter((i) => i !== step.index)
                .map((i) => (
                  <button key={i} onClick={() => onJump(i)}>
                    #{i}
                  </button>
                ))}
            </span>
          )}
        </div>
      ))}
      <dl>
        <dt>started</dt>
        <dd className="mono">+{fmtDuration(step.started_at - startAt)}</dd>
        <dt>duration</dt>
        <dd className="mono">{fmtDuration(step.duration_ms)}</dd>
        {(step.tokens_in > 0 || step.tokens_out > 0) && (
          <>
            <dt>tokens</dt>
            <dd className="mono">
              {step.tokens_in} in, {step.tokens_out} out
            </dd>
          </>
        )}
      </dl>
      {step.error && (
        <>
          <h3 className="error-text">Error</h3>
          <pre className="payload error">{step.error}</pre>
        </>
      )}
      {step.input !== null && step.input !== undefined && (
        <>
          <h3>Input</h3>
          <pre className="payload">{pretty(step.input)}</pre>
        </>
      )}
      {step.output !== null && step.output !== undefined && (
        <>
          <h3>Output</h3>
          <pre className={`payload${step.status === "error" ? " error" : ""}`}>{pretty(step.output)}</pre>
        </>
      )}
      {step.files.length > 0 && (
        <>
          <h3>Files touched</h3>
          {step.files.map((f) => (
            <FileDiff key={f.path} file={f} />
          ))}
        </>
      )}
    </div>
  );
}
