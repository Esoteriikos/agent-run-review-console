// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import Timeline from "./Timeline";
import sample from "../../test/run-07.json";
import type { Run } from "../api";

const run = sample as unknown as Run;

describe("Timeline", () => {
  it("draws one bar per step and marks findings", () => {
    const onSelect = vi.fn();
    const { container } = render(
      <Timeline steps={run.steps} selected={null} onSelect={onSelect} findings={run.failures.findings} />,
    );
    expect(container.querySelectorAll("rect.step")).toHaveLength(run.steps.length);
    expect(container.querySelectorAll("rect.step.kind-model_call").length).toBeGreaterThan(5);
    expect(screen.getByTestId("finding-ignored_result").textContent).toContain("#33");
    // token labels appear on model calls
    expect(container.querySelectorAll("text.tokens").length).toBeGreaterThan(0);
  });

  it("selects a step on click and highlights it", () => {
    const onSelect = vi.fn();
    const { container, rerender } = render(<Timeline steps={run.steps} selected={null} onSelect={onSelect} />);
    fireEvent.click(screen.getByTestId("step-5").querySelector("rect")!);
    expect(onSelect).toHaveBeenCalledWith(5);
    rerender(<Timeline steps={run.steps} selected={5} onSelect={onSelect} />);
    expect(container.querySelectorAll("rect.step.selected")).toHaveLength(1);
    expect(screen.getByTestId("step-5").querySelector("rect")!.classList.contains("selected")).toBe(true);
  });

  it("draws a very long run with a few bars per pixel and leads to its errors", () => {
    const steps = Array.from({ length: 150_000 }, (_, i) => ({
      ...run.steps[0],
      index: i,
      kind: i % 2 ? ("tool_result" as const) : ("model_call" as const),
      started_at: i * 100,
      ended_at: i * 100 + 90,
      status: i === 90_001 ? ("error" as const) : ("ok" as const),
    }));
    const onSelect = vi.fn();
    const { container } = render(<Timeline steps={steps} selected={90_003} onSelect={onSelect} />);
    expect(container.querySelectorAll("rect.step").length).toBeLessThan(2000);
    expect(container.querySelectorAll("rect.step.selected")).toHaveLength(1);
    fireEvent.click(container.querySelector("rect.step.status-error")!);
    expect(onSelect).toHaveBeenCalledWith(90_001);
  });

  it("renders a message when there are no steps", () => {
    render(<Timeline steps={[]} selected={null} onSelect={() => {}} />);
    expect(screen.getByText("No steps.")).toBeInTheDocument();
  });
});
