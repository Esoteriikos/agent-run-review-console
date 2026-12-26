import { useEffect, useState } from "react";
import type { Comparison, Run, Step } from "../api";
import { api } from "../api";
import { fmtDuration, fmtTokens, kindLabel } from "../format";
import { hrefFor, navigate } from "../routes";
import { revealRow } from "../scroll";
import StepInspector from "../components/StepInspector";

function cell(step: Step | undefined, startAt: number) {
  if (!step) return <td className="muted">—</td>;
  return (
    <td className={`status-${step.status}`}>
      <span className="mono muted">#{step.index}</span> <span className={`badge kind-${step.kind}`}>{kindLabel(step.kind)}</span>{" "}
      <span className="mono name">{step.name}</span>
      <div className="muted" style={{ fontSize: 12 }}>
        +{fmtDuration(step.started_at - startAt)} · {fmtDuration(step.duration_ms)}
        {step.tokens_in + step.tokens_out ? ` · ${fmtTokens(step.tokens_in + step.tokens_out)} tok` : ""}
        {step.status === "error" ? " · error" : ""}
      </div>
    </td>
  );
}

const MATCH_LABEL = { same: "same", changed: "changed", only_a: "only in A", only_b: "only in B" } as const;

export default function CompareView({ a, b }: { a: string; b: string }) {
  const [cmp, setCmp] = useState<Comparison | null>(null);
  const [runA, setRunA] = useState<Run | null>(null);
  const [runB, setRunB] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [row, setRow] = useState<number | null>(null);

  useEffect(() => {
    setCmp(null);
    setRow(null);
    Promise.all([api.compare(a, b), api.getRun(a), api.getRun(b)])
      .then(([c, ra, rb]) => {
        setCmp(c);
        setRunA(ra);
        setRunB(rb);
        setRow(c.first_difference);
      })
      .catch((e: Error) => setError(e.message));
  }, [a, b]);

  if (error) return <p className="error-text">{error}</p>;
  if (!cmp || !runA || !runB) return <p className="muted">Loading…</p>;
  const pair = row !== null ? cmp.pairs[row] : null;

  return (
    <div className="compare-layout">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h1>
          Compare <a href={hrefFor({ view: "run", id: a, step: null })}>{cmp.a.name}</a> (A) with{" "}
          <a href={hrefFor({ view: "run", id: b, step: null })}>{cmp.b.name}</a> (B)
        </h1>
        <button onClick={() => navigate({ view: "list" })}>← all runs</button>
      </div>
      <div className="row panel" data-testid="compare-summary">
        <span>
          similarity <strong className="mono">{(cmp.similarity * 100).toFixed(0)}%</strong>
        </span>
        <span>
          same <strong className="mono">{cmp.counts.same}</strong>
        </span>
        <span>
          changed <strong className="mono">{cmp.counts.changed}</strong>
        </span>
        <span>
          only A <strong className="mono">{cmp.counts.only_a}</strong>
        </span>
        <span>
          only B <strong className="mono">{cmp.counts.only_b}</strong>
        </span>
        <span>
          duration <span className="mono">{fmtDuration(cmp.a.duration_ms)}</span> vs{" "}
          <span className="mono">{fmtDuration(cmp.b.duration_ms)}</span>
        </span>
        <span>
          tokens <span className="mono">{fmtTokens(cmp.a.tokens_in + cmp.a.tokens_out)}</span> vs{" "}
          <span className="mono">{fmtTokens(cmp.b.tokens_in + cmp.b.tokens_out)}</span>
        </span>
        <button
          disabled={cmp.first_difference === null}
          onClick={() => {
            setRow(cmp.first_difference);
            revealRow(`pair-${cmp.first_difference}`);
          }}
          data-testid="first-difference"
        >
          {cmp.first_difference === null ? "No difference" : `Jump to first difference (row ${cmp.first_difference})`}
        </button>
        {cmp.a_failures.earliest && (
          <span className="badge finding">
            A fails first at #{cmp.a_failures.earliest.step_index} ({cmp.a_failures.earliest.heuristic.replace("_", " ")})
          </span>
        )}
        {cmp.b_failures.earliest && (
          <span className="badge finding">
            B fails first at #{cmp.b_failures.earliest.step_index} ({cmp.b_failures.earliest.heuristic.replace("_", " ")})
          </span>
        )}
      </div>
      <div className="step-list" style={{ marginTop: 12, maxHeight: "50vh" }}>
        <table className="grid" data-testid="compare-table">
          <thead>
            <tr>
              <th>A: {cmp.a.name}</th>
              <th className="match">match</th>
              <th>B: {cmp.b.name}</th>
            </tr>
          </thead>
          <tbody>
            {cmp.pairs.map((p, i) => (
              <tr
                key={i}
                id={`pair-${i}`}
                className={`clickable match-${p.match}${row === i ? " selected" : ""}`}
                onClick={() => setRow(i)}
                data-match={p.match}
              >
                {cell(p.a !== null ? runA.steps[p.a] : undefined, runA.started_at)}
                <td className="match">{MATCH_LABEL[p.match]}</td>
                {cell(p.b !== null ? runB.steps[p.b] : undefined, runB.started_at)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pair && (
        <div className="pair-inspectors">
          <StepInspector step={pair.a !== null ? runA.steps[pair.a] : null} startAt={runA.started_at} findings={cmp.a_failures.findings} />
          <StepInspector step={pair.b !== null ? runB.steps[pair.b] : null} startAt={runB.started_at} findings={cmp.b_failures.findings} />
        </div>
      )}
    </div>
  );
}
