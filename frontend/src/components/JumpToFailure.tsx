import { useState } from "react";
import type { Failures } from "../api";
import { HEURISTIC_LABELS } from "../api";

export interface JumpToFailureProps {
  failures: Failures;
  onJump: (index: number) => void;
}

export default function JumpToFailure({ failures, onJump }: JumpToFailureProps) {
  const [choice, setChoice] = useState<string>("earliest");
  const chosen =
    choice === "earliest" ? failures.earliest : (failures.findings.find((f) => f.heuristic === choice) ?? null);
  return (
    <div className="jump" data-testid="jump">
      <button
        className="primary"
        disabled={!chosen}
        onClick={() => chosen && onJump(chosen.step_index)}
        data-testid="jump-button"
      >
        {chosen ? `Jump to first failure (#${chosen.step_index})` : "No failure found"}
      </button>
      <label>
        heuristic{" "}
        <select value={choice} onChange={(e) => setChoice(e.target.value)} data-testid="jump-select">
          <option value="earliest">earliest of all</option>
          {failures.findings.map((f) => (
            <option key={f.heuristic} value={f.heuristic}>
              {HEURISTIC_LABELS[f.heuristic] ?? f.heuristic} (#{f.step_index})
            </option>
          ))}
        </select>
      </label>
      {chosen && (
        <span className="reason" data-testid="jump-reason">
          <strong>{HEURISTIC_LABELS[chosen.heuristic] ?? chosen.heuristic}:</strong> {chosen.reason}
        </span>
      )}
      {!chosen && failures.findings.length === 0 && (
        <span className="reason">None of the four heuristics fired on this run.</span>
      )}
    </div>
  );
}
