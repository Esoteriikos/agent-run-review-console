import { useEffect, useState } from "react";
import type { Step } from "../api";
import { api } from "../api";
import type { StepInspectorProps } from "./StepInspector";
import StepInspector from "./StepInspector";

type Props = Omit<StepInspectorProps, "step"> & { runId: string; index: number | null };

/** Fetches one step's content and shows it. The run itself only carries an outline of its steps. */
export default function StepPanel({ runId, index, ...rest }: Props) {
  const [step, setStep] = useState<Step | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true; // a slow answer must not replace a later selection
    setStep(null);
    setError(null);
    if (index !== null) {
      api
        .getStep(runId, index)
        .then((s) => current && setStep(s))
        .catch((e: Error) => current && setError(e.message));
    }
    return () => {
      current = false;
    };
  }, [runId, index]);

  if (index === null || step) return <StepInspector step={step} {...rest} />;
  return (
    <div className="panel inspector" data-testid="inspector">
      {error ? <p className="error-text">{error}</p> : <p className="muted">Loading step {index}…</p>}
    </div>
  );
}
