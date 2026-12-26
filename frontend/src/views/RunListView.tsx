import { useCallback, useEffect, useState } from "react";
import type { RunSummary } from "../api";
import { api, HEURISTIC_LABELS } from "../api";
import { fmtDuration, fmtTokens } from "../format";
import { hrefFor, navigate } from "../routes";
import Upload from "../components/Upload";

export default function RunListView() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);

  const reload = useCallback(() => {
    api
      .listRuns()
      .then((r) => setRuns([...r].sort((a, b) => a.name.localeCompare(b.name))))
      .catch((e: Error) => setError(e.message));
  }, []);
  useEffect(reload, [reload]);

  function toggle(id: string) {
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-2)));
  }

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h1>Runs</h1>
        <div className="row">
          <button
            disabled={picked.length !== 2}
            onClick={() => navigate({ view: "compare", a: picked[0], b: picked[1] })}
            data-testid="compare-button"
          >
            Compare selected ({picked.length}/2)
          </button>
        </div>
      </div>
      <Upload onDone={reload} />
      {error && <p className="error-text">{error}</p>}
      {runs === null && !error && <p className="muted">Loading…</p>}
      {runs && (
        <table className="grid" style={{ marginTop: 12 }} data-testid="run-table">
          <thead>
            <tr>
              <th></th>
              <th>run</th>
              <th>format</th>
              <th className="num">steps</th>
              <th className="num">duration</th>
              <th className="num">tokens</th>
              <th className="num">errors</th>
              <th>first failure</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.id}>
                <td>
                  <input
                    type="checkbox"
                    checked={picked.includes(r.id)}
                    onChange={() => toggle(r.id)}
                    aria-label={`select ${r.name} for comparison`}
                  />
                </td>
                <td>
                  <a href={hrefFor({ view: "run", id: r.id, step: null })}>{r.name}</a>
                  <div className="muted" style={{ fontSize: 12, maxWidth: 520 }}>
                    {r.task}
                  </div>
                </td>
                <td className="mono">{r.source_format}</td>
                <td className="num mono">{r.step_count}</td>
                <td className="num mono">{fmtDuration(r.duration_ms)}</td>
                <td className="num mono">{fmtTokens(r.tokens_in + r.tokens_out)}</td>
                <td className="num mono">{r.error_count || ""}</td>
                <td>
                  {r.earliest_failure ? (
                    <a href={hrefFor({ view: "run", id: r.id, step: r.earliest_failure.step_index })}>
                      <span className="badge finding">
                        {HEURISTIC_LABELS[r.earliest_failure.heuristic] ?? r.earliest_failure.heuristic} at #
                        {r.earliest_failure.step_index}
                      </span>
                    </a>
                  ) : (
                    <span className="muted">none</span>
                  )}
                </td>
              </tr>
            ))}
            {runs.length === 0 && (
              <tr>
                <td colSpan={8} className="muted">
                  No runs yet. Upload a trace above.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      )}
    </div>
  );
}
