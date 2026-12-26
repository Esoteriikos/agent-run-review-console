// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import JumpToFailure from "./JumpToFailure";
import type { Failures } from "../api";

const loop = {
  rule: "retry_loop",
  step_index: 12,
  evidence_index: 10,
  reason: "loop",
  related: [13, 16],
  weight: 0.05,
};
const boom = { rule: "failed_action", step_index: 14, evidence_index: 14, reason: "boom", related: [], weight: 0.363 };
const failures: Failures = { findings: [boom, loop], jump: boom };

describe("JumpToFailure", () => {
  it("jumps to the most likely finding by default", () => {
    const onJump = vi.fn();
    render(<JumpToFailure failures={failures} onJump={onJump} />);
    const button = screen.getByTestId("jump-button");
    expect(button).toHaveTextContent("Jump to likely failure (#14)");
    fireEvent.click(button);
    expect(onJump).toHaveBeenCalledWith(14);
    expect(screen.getByTestId("jump-reason")).toHaveTextContent("failed action");
    expect(screen.getByTestId("jump-reason")).toHaveTextContent("right in 36% of labelled runs");
    expect(screen.queryByTestId("jump-evidence")).toBeNull();
  });

  it("offers the other findings and the step that shows the mistake", () => {
    const onJump = vi.fn();
    render(<JumpToFailure failures={failures} onJump={onJump} />);
    fireEvent.change(screen.getByTestId("jump-select"), { target: { value: "1" } });
    fireEvent.click(screen.getByTestId("jump-button"));
    fireEvent.click(screen.getByTestId("jump-evidence"));
    expect(onJump.mock.calls).toEqual([[12], [10]]);
  });

  it("is disabled when nothing fired", () => {
    render(<JumpToFailure failures={{ findings: [], jump: null }} onJump={() => {}} />);
    expect(screen.getByTestId("jump-button")).toBeDisabled();
    expect(screen.getByTestId("jump-button")).toHaveTextContent("No failure found");
  });
});
