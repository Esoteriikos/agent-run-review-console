import { useState } from "react";
import type { Failures } from "../api";
import { ruleLabel } from "../api";

export interface JumpToFailureProps {
  failures: Failures;
  onJump: (index: number) => void;
}

export default function JumpToFailure({ failures, onJump }: JumpToFailureProps) {
  const [picked, setPicked] = useState(0);
  // Findings come most likely first, so the first one is the default jump.
  const chosen = failures.findings[picked] ?? null;
  return (
    <div className="jump" data-testid="jump">
      <button
        className="primary"
        disabled={!chosen}
        onClick={() => chosen && onJump(chosen.step_index)}
        data-testid="jump-button"
      >
        {chosen ? `Jump to ${picked === 0 ? "likely failure" : "finding"} (#${chosen.step_index})` : "No failure found"}
      </button>
      {failures.findings.length > 1 && (
        <label>
          finding{" "}
          <select value={picked} onChange={(e) => setPicked(Number(e.target.value))} data-testid="jump-select">
            {failures.findings.map((f, i) => (
              <option key={f.rule} value={i}>
                {i + 1}. {ruleLabel(f)} (#{f.step_index})
              </option>
            ))}
          </select>
        </label>
      )}
      {chosen && (
        <span className="reason" data-testid="jump-reason">
          <strong>{ruleLabel(chosen)}:</strong> {chosen.reason}
          {chosen.evidence_index !== chosen.step_index && (
            <>
              {" "}
              <button onClick={() => onJump(chosen.evidence_index)} data-testid="jump-evidence">
                seen at #{chosen.evidence_index}
              </button>
            </>
          )}{" "}
          <span className="muted" title="Share of labelled public runs in which this rule named the marked step">
            right in {Math.round(chosen.weight * 100)}% of labelled runs
          </span>
        </span>
      )}
      {!chosen && <span className="reason">No rule fired on this run.</span>}
    </div>
  );
}
