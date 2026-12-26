import type { Finding, Step } from "../api";
import { ruleLabel } from "../api";
import { fmtDuration, fmtTokens, kindLabel } from "../format";

export interface StepListProps {
  steps: Step[];
  selected: number | null;
  onSelect: (index: number) => void;
  findings?: Finding[];
  startAt: number;
}

export default function StepList({ steps, selected, onSelect, findings = [], startAt }: StepListProps) {
  const marks = new Map<number, string[]>();
  for (const f of findings) {
    marks.set(f.step_index, [...(marks.get(f.step_index) ?? []), ruleLabel(f)]);
  }
  return (
    <div className="step-list" data-testid="step-list">
      <table className="grid">
        <thead>
          <tr>
            <th>#</th>
            <th>at</th>
            <th>kind</th>
            <th>name</th>
            <th className="num">duration</th>
            <th className="num">tokens</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {steps.map((s) => (
            <tr
              key={s.index}
              id={`step-row-${s.index}`}
              className={`clickable status-${s.status}${selected === s.index ? " selected" : ""}`}
              onClick={() => onSelect(s.index)}
              aria-selected={selected === s.index}
            >
              <td className="mono">{s.index}</td>
              <td className="mono muted">+{fmtDuration(s.started_at - startAt)}</td>
              <td>
                <span className={`badge kind-${s.kind}`}>{kindLabel(s.kind)}</span>
              </td>
              <td className="name mono">{s.name}</td>
              <td className="num mono">{fmtDuration(s.duration_ms)}</td>
              <td className="num mono">{s.tokens_in + s.tokens_out ? fmtTokens(s.tokens_in + s.tokens_out) : ""}</td>
              <td>
                {s.status === "error" && <span className="badge error">error</span>}{" "}
                {(marks.get(s.index) ?? []).map((h) => (
                  <span key={h} className="badge finding">
                    {h}
                  </span>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
