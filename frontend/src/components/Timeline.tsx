import { useMemo } from "react";
import type { Finding, StepKind, StepOutline } from "../api";
import { ruleLabel } from "../api";
import { fmtDuration, fmtTokens } from "../format";

const LANES: StepKind[] = ["model_call", "tool_call", "tool_result", "error"];
const LANE_LABEL: Record<StepKind, string> = {
  model_call: "model",
  tool_call: "tool call",
  tool_result: "tool result",
  error: "error",
};

/** With more steps than this, bars that start in the same pixel of a lane are drawn as one. */
export const MERGE_ABOVE = 1000;

/** One drawn bar: the steps it stands for, and the one a click selects. */
interface Bar {
  steps: StepOutline[];
  target: StepOutline;
  end: number;
}

function toBars(steps: StepOutline[], pixel: (t: number) => number): Bar[] {
  const bars = new Map<string | number, Bar>();
  for (const s of steps) {
    const key = steps.length > MERGE_ABOVE ? `${s.kind} ${Math.floor(pixel(s.started_at))}` : s.index;
    const bar = bars.get(key);
    if (!bar) {
      bars.set(key, { steps: [s], target: s, end: s.ended_at });
      continue;
    }
    bar.steps.push(s);
    bar.end = Math.max(bar.end, s.ended_at);
    if (s.status === "error" && bar.target.status !== "error") bar.target = s;
  }
  return [...bars.values()];
}

function describe({ steps, target: s }: Bar): string {
  if (steps.length > 1) {
    const errors = steps.filter((x) => x.status === "error").length;
    return `${steps.length} steps, #${steps[0].index} to #${steps[steps.length - 1].index}${
      errors ? `\n${errors} with an error, first #${s.index}` : ""
    }`;
  }
  const tokens = s.tokens_in + s.tokens_out;
  return `#${s.index} ${s.kind} ${s.name}\n${fmtDuration(s.duration_ms)}${
    tokens ? `, ${s.tokens_in} in / ${s.tokens_out} out tokens` : ""
  }${s.status === "error" ? "\nerror" : ""}`;
}

export interface TimelineProps {
  steps: StepOutline[];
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
  // Not Math.min(...steps): a call takes a limited number of arguments.
  const [t0, t1] = useMemo(
    () => steps.reduce(([a, b], s) => [Math.min(a, s.started_at), Math.max(b, s.ended_at)], [Infinity, -Infinity]),
    [steps],
  );
  const span = Math.max(1, t1 - t0);
  const x = (t: number) => left + ((t - t0) / span) * (width - left - 8);
  const bars = useMemo(
    () => toBars(steps, (t) => ((t - t0) / span) * (width - left - 8)),
    [steps, t0, span, width, left],
  );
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
      {bars.map((bar) => {
        const s = bar.target;
        const lane = LANES.indexOf(s.kind);
        const x0 = x(bar.steps[0].started_at);
        const w = Math.max(bar.steps.length > 1 ? 1 : 3, x(bar.end) - x0);
        const y = top + lane * laneH + 4;
        const tokens = s.tokens_in + s.tokens_out;
        const isSelected = bar.steps.some((b) => b.index === selected);
        return (
          <g key={s.index} onClick={() => onSelect(s.index)} data-testid={`step-${s.index}`}>
            <rect
              className={`step kind-${s.kind} status-${s.status}${isSelected ? " selected" : ""}`}
              x={x0}
              y={y}
              width={w}
              height={laneH - 8}
              rx={w > 4 ? 2 : 0}
            />
            {s.kind === "model_call" && bar.steps.length === 1 && tokens > 0 && w >= 18 && (
              <text className="tokens" x={x0 + w / 2} y={y - 2} textAnchor="middle">
                {fmtTokens(tokens)}
              </text>
            )}
            <title>{describe(bar)}</title>
          </g>
        );
      })}
      {[...findingAt.values()].map((f) => {
        const s = steps[f.step_index];
        if (!s) return null;
        const xf = x(s.started_at);
        return (
          <g key={f.rule} className="finding" data-testid={`finding-${f.rule}`}>
            <line x1={xf} x2={xf} y1={4} y2={top + LANES.length * laneH} />
            <text x={xf + 3} y={13}>
              {ruleLabel(f)} (#{f.step_index})
            </text>
          </g>
        );
      })}
    </svg>
  );
}
