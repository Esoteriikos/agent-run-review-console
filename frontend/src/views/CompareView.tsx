import { useEffect, useState } from "react";
import type { Comparison, Run, StepOutline } from "../api";
import { api, ruleLabel } from "../api";
import { fmtDuration, fmtTokens, kindLabel } from "../format";
import { hrefFor, navigate } from "../routes";
import { revealRow } from "../scroll";
import RowList from "../components/RowList";
import StepPanel from "../components/StepPanel";

function cell(step: StepOutline | undefined, startAt: number) {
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
            if (cmp.first_difference !== null) revealRow("pair-", cmp.first_difference);
          }}
          data-testid="first-difference"
        >
          {cmp.first_difference === null ? "No difference" : `Jump to first difference (row ${cmp.first_difference})`}
        </button>
        {cmp.a_failures.jump && (
          <span className="badge finding">
            A likely fails at #{cmp.a_failures.jump.step_index} ({ruleLabel(cmp.a_failures.jump)})
          </span>
        )}
        {cmp.b_failures.jump && (
          <span className="badge finding">
            B likely fails at #{cmp.b_failures.jump.step_index} ({ruleLabel(cmp.b_failures.jump)})
          </span>
        )}
      </div>
      <div style={{ marginTop: 12 }}>
        <RowList
          prefix="pair-"
          testId="compare-table"
          className="pairs"
          maxHeight="50vh"
          count={cmp.pairs.length}
          rowHeight={56}
          head={
            <tr>
              <th>A: {cmp.a.name}</th>
              <th className="match">match</th>
              <th>B: {cmp.b.name}</th>
            </tr>
          }
          row={(i) => {
            const p = cmp.pairs[i];
            return (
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
            );
          }}
        />
      </div>
      {pair && (
        <div className="pair-inspectors">
          <StepPanel runId={a} index={pair.a} startAt={runA.started_at} findings={cmp.a_failures.findings} />
          <StepPanel runId={b} index={pair.b} startAt={runB.started_at} findings={cmp.b_failures.findings} />
        </div>
      )}
    </div>
  );
}
