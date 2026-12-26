import { useState } from "react";
import { api } from "../api";
import { navigate } from "../routes";

const FORMATS = ["auto", "jsonl", "otel", "langsmith", "anthropic_messages", "openai_messages", "agent_chat", "internal"];

export default function Upload({ onDone }: { onDone?: () => void }) {
  const [format, setFormat] = useState("auto");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.upload(file, format);
      onDone?.();
      navigate({ view: "run", id: res.id, step: res.failures.earliest?.step_index ?? null });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  }

  return (
    <div className="upload panel">
      <label>
        Upload a run{" "}
        <input type="file" accept=".json,.jsonl,.ndjson,.txt" onChange={onFile} disabled={busy} data-testid="upload-input" />
      </label>
      <label>
        format{" "}
        <select value={format} onChange={(e) => setFormat(e.target.value)}>
          {FORMATS.map((f) => (
            <option key={f} value={f}>
              {f}
            </option>
          ))}
        </select>
      </label>
      {busy && <span className="muted">uploading…</span>}
      {error && <span className="error-text">{error}</span>}
    </div>
  );
}
