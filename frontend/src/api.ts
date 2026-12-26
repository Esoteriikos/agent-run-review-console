export type StepKind = "model_call" | "tool_call" | "tool_result" | "error";

export interface FileChange {
  path: string;
  before: string | null;
  after: string | null;
}

/** What the timeline and the step list draw. */
export interface StepOutline {
  index: number;
  kind: StepKind;
  name: string;
  started_at: number;
  ended_at: number;
  duration_ms: number;
  status: "ok" | "error";
  tokens_in: number;
  tokens_out: number;
}

export interface Step extends StepOutline {
  input: unknown;
  output: unknown;
  error: string | null;
  files: FileChange[];
  attributes: Record<string, unknown>;
}

export interface Finding {
  rule: string;
  /** The step to blame. */
  step_index: number;
  /** The step where the mistake can be seen, often a later one. */
  evidence_index: number;
  reason: string;
  related: number[];
  /** How often this rule was right on labelled runs, 0 to 1. */
  weight: number;
}

export interface Failures {
  findings: Finding[];
  jump: Finding | null;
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
  failure?: Finding | null;
}

export interface Run extends RunSummary {
  steps: StepOutline[];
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

export const RULE_LABELS: Record<string, string> = {
  failed_action: "failed action",
  named_not_called: "tool named, not called",
  never_used_tools: "never used a tool",
  undeclared_argument: "unknown argument",
  invented_data: "made-up values",
  next_speaker_complains: "next step complains",
  empty_result: "empty result",
  off_target_page: "page misses the request",
  retry_loop: "retry loop",
  ignored_result: "ignored tool result",
  task_drift: "drift from the task",
};

export const ruleLabel = (f: Finding) => RULE_LABELS[f.rule] ?? f.rule;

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
  getStep: (id: string, index: number) =>
    fetch(`/api/runs/${encodeURIComponent(id)}/steps/${index}`).then((r) => json<Step>(r)),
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
