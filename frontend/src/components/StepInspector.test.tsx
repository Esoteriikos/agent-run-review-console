// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import StepInspector from "./StepInspector";
import type { Step } from "../api";

const base: Step = {
  index: 7,
  kind: "tool_call",
  name: "edit_file",
  started_at: 10_000,
  ended_at: 10_050,
  duration_ms: 50,
  status: "ok",
  input: { path: "a.py", old_text: "x = 1", new_text: "x = 2" },
  output: null,
  tokens_in: 0,
  tokens_out: 0,
  error: null,
  files: [{ path: "a.py", before: "import os\nx = 1\n", after: "import os\nx = 2\n" }],
  attributes: {},
};

describe("StepInspector", () => {
  it("shows input and a line diff of touched files", () => {
    const { container } = render(<StepInspector step={base} startAt={0} />);
    expect(screen.getByText(/Step 7/)).toBeInTheDocument();
    expect(screen.getByText("Input")).toBeInTheDocument();
    expect(screen.getByTestId("file-diff")).toBeInTheDocument();
    expect(container.querySelectorAll(".line.add")).toHaveLength(1);
    expect(container.querySelectorAll(".line.del")).toHaveLength(1);
    expect(container.querySelector(".line.add")!.textContent).toContain("x = 2");
  });

  it("shows error text and the finding that points at the step", () => {
    const step: Step = { ...base, kind: "tool_result", status: "error", error: "Error: no match", output: "Error: no match", files: [] };
    const onJump = vi.fn();
    render(
      <StepInspector
        step={step}
        startAt={0}
        onJump={onJump}
        findings={[{ rule: "ignored_result", step_index: 8, evidence_index: 7, reason: "ignored", related: [], weight: 0.03 }]}
      />,
    );
    expect(screen.getByText("Error")).toBeInTheDocument();
    expect(screen.getByTestId("step-finding")).toHaveTextContent("ignored tool result");
    screen.getByRole("button", { name: "#8" }).click();
    expect(onJump).toHaveBeenCalledWith(8);
  });

  it("prompts when nothing is selected", () => {
    render(<StepInspector step={null} startAt={0} />);
    expect(screen.getByText(/Select a step/)).toBeInTheDocument();
  });
});
