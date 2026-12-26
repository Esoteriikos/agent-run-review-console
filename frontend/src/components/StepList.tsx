import { useMemo } from "react";
import type { Finding, StepOutline } from "../api";
import { ruleLabel } from "../api";
import { fmtDuration, fmtTokens, kindLabel } from "../format";
import RowList from "./RowList";

export interface StepListProps {
  steps: StepOutline[];
  selected: number | null;
  onSelect: (index: number) => void;
  findings?: Finding[];
  startAt: number;
}

export default function StepList({ steps, selected, onSelect, findings = [], startAt }: StepListProps) {
  const marks = useMemo(() => {
    const at = new Map<number, string[]>();
    for (const f of findings) at.set(f.step_index, [...(at.get(f.step_index) ?? []), ruleLabel(f)]);
    return at;
  }, [findings]);

  function row(i: number) {
    const s = steps[i];
    return (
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
    );
  }

  return (
    <RowList
      prefix="step-row-"
      testId="step-list"
      className="steps"
      count={steps.length}
      rowHeight={36}
      row={row}
      head={
        <tr>
          <th>#</th>
          <th>at</th>
          <th>kind</th>
          <th>name</th>
          <th className="num">duration</th>
          <th className="num">tokens</th>
          <th></th>
        </tr>
      }
    />
  );
}
