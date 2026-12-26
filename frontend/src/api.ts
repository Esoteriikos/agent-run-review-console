export type StepKind = "model_call" | "tool_call" | "tool_result" | "error";

export interface FileChange {
  path: string;
  before: string | null;
  after: string | null;
}

export interface Step {
  index: number;
  kind: StepKind;
  name: string;
  started_at: number;
  ended_at: number;
  duration_ms: number;
  status: "ok" | "error";
  input: unknown;
  output: unknown;
  tokens_in: number;
  tokens_out: number;
  error: string | null;
  files: FileChange[];
  attributes: Record<string, unknown>;
}

export interface Finding {
  heuristic: string;
  step_index: number;
  reason: string;
  end_index: number | null;
  related: number[] | null;
}

export interface Failures {
  findings: Finding[];
  earliest: Finding | null;
}

export interface RunSummary {
  id: string;
  name: string;
  task: string;
  source_format: string;
  step_count: number;
  started_at: number;
  ended_at: number;
  duration_ms: number;
  tokens_in: number;
  tokens_out: number;
  error_count: number;
  earliest_failure?: Finding | null;
}

export interface Run extends RunSummary {
  steps: Step[];
  failures: Failures;
  metadata: Record<string, unknown>;
}

export type Match = "same" | "changed" | "only_a" | "only_b";

export interface Pair {
  a: number | null;
  b: number | null;
  match: Match;
}

export interface Comparison {
  a: RunSummary;
  b: RunSummary;
  pairs: Pair[];
  counts: Record<Match, number>;
  first_difference: number | null;
  similarity: number;
  a_failures: Failures;
  b_failures: Failures;
}

export const HEURISTIC_LABELS: Record<string, string> = {
  first_error: "first error",
  retry_loop: "first retry loop",
  ignored_result: "first ignored tool result",
  task_drift: "first drift from the task",
};

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // keep statusText
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  listRuns: () => fetch("/api/runs").then((r) => json<RunSummary[]>(r)),
  getRun: (id: string) => fetch(`/api/runs/${encodeURIComponent(id)}`).then((r) => json<Run>(r)),
  compare: (a: string, b: string) =>
    fetch(`/api/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`).then((r) =>
      json<Comparison>(r),
    ),
  deleteRun: (id: string) =>
    fetch(`/api/runs/${encodeURIComponent(id)}`, { method: "DELETE" }).then((r) => json<void>(r)),
  upload: (file: File, format?: string) => {
    const params = new URLSearchParams();
    if (format && format !== "auto") params.set("format", format);
    const form = new FormData();
    form.append("file", file, file.name);
    return fetch(`/api/runs?${params.toString()}`, { method: "POST", body: form }).then((r) =>
      json<RunSummary & { failures: Failures }>(r),
    );
  },
};
