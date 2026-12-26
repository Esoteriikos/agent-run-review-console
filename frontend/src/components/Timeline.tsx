import { useMemo } from "react";
import type { Finding, Step, StepKind } from "../api";
import { HEURISTIC_LABELS } from "../api";
import { fmtDuration, fmtTokens } from "../format";

const LANES: StepKind[] = ["model_call", "tool_call", "tool_result", "error"];
const LANE_LABEL: Record<StepKind, string> = {
  model_call: "model",
  tool_call: "tool call",
  tool_result: "tool result",
  error: "error",
};

export interface TimelineProps {
  steps: Step[];
  selected: number | null;
  onSelect: (index: number) => void;
  findings?: Finding[];
  width?: number;
}

export default function Timeline({ steps, selected, onSelect, findings = [], width = 960 }: TimelineProps) {
  const laneH = 26;
  const left = 78;
  const top = 32;
  const height = top + LANES.length * laneH + 28;
  const t0 = useMemo(() => Math.min(...steps.map((s) => s.started_at)), [steps]);
  const t1 = useMemo(() => Math.max(...steps.map((s) => s.ended_at)), [steps]);
  const span = Math.max(1, t1 - t0);
  const x = (t: number) => left + ((t - t0) / span) * (width - left - 8);
  const ticks = useMemo(() => {
    const n = 6;
    return Array.from({ length: n + 1 }, (_, i) => t0 + (span * i) / n);
  }, [t0, span]);
  const findingAt = new Map<number, Finding>();
  for (const f of findings) if (!findingAt.has(f.step_index)) findingAt.set(f.step_index, f);

  if (steps.length === 0) return <p className="muted">No steps.</p>;

  return (
    <svg
      className="timeline"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={`timeline of ${steps.length} steps`}
      data-testid="timeline"
    >
      {LANES.map((lane, i) => (
        <g key={lane}>
          <text className="lane-label" x={6} y={top + i * laneH + laneH / 2 + 4}>
            {LANE_LABEL[lane]}
          </text>
          <line x1={left} x2={width} y1={top + (i + 1) * laneH} y2={top + (i + 1) * laneH} stroke="#eee" />
        </g>
      ))}
      {ticks.map((t, i) => (
        <g key={i} className="tick">
          <line x1={x(t)} x2={x(t)} y1={top} y2={top + LANES.length * laneH} />
          <text x={x(t)} y={height - 8} textAnchor={i === ticks.length - 1 ? "end" : "middle"}>
            {fmtDuration(t - t0)}
          </text>
        </g>
      ))}
      {steps.map((s) => {
        const lane = LANES.indexOf(s.kind);
        const x0 = x(s.started_at);
        const w = Math.max(3, x(s.ended_at) - x0);
        const y = top + lane * laneH + 4;
        const tokens = s.tokens_in + s.tokens_out;
        const cls = `step kind-${s.kind} status-${s.status}${selected === s.index ? " selected" : ""}`;
        return (
          <g key={s.index} onClick={() => onSelect(s.index)} data-testid={`step-${s.index}`}>
            <rect className={cls} x={x0} y={y} width={w} height={laneH - 8} rx={2} />
            {s.kind === "model_call" && tokens > 0 && w >= 18 && (
              <text className="tokens" x={x0 + w / 2} y={y - 2} textAnchor="middle">
                {fmtTokens(tokens)}
              </text>
            )}
            <title>
              {`#${s.index} ${s.kind} ${s.name}\n${fmtDuration(s.duration_ms)}${
                tokens ? `, ${s.tokens_in} in / ${s.tokens_out} out tokens` : ""
              }${s.status === "error" ? "\nerror" : ""}`}
            </title>
          </g>
        );
      })}
      {[...findingAt.values()].map((f) => {
        const s = steps[f.step_index];
        if (!s) return null;
        const xf = x(s.started_at);
        return (
          <g key={f.heuristic} className="finding" data-testid={`finding-${f.heuristic}`}>
            <line x1={xf} x2={xf} y1={4} y2={top + LANES.length * laneH} />
            <text x={xf + 3} y={13}>
              {HEURISTIC_LABELS[f.heuristic] ?? f.heuristic} (#{f.step_index})
            </text>
          </g>
        );
      })}
    </svg>
  );
}
