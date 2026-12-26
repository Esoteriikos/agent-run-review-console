// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import JumpToFailure from "./JumpToFailure";
import type { Failures } from "../api";

const failures: Failures = {
  findings: [
    { heuristic: "retry_loop", step_index: 10, reason: "loop", end_index: 16, related: [10, 13, 16] },
    { heuristic: "first_error", step_index: 14, reason: "boom", end_index: null, related: null },
  ],
  earliest: { heuristic: "retry_loop", step_index: 10, reason: "loop", end_index: 16, related: [10, 13, 16] },
};

describe("JumpToFailure", () => {
  it("jumps to the earliest finding by default", () => {
    const onJump = vi.fn();
    render(<JumpToFailure failures={failures} onJump={onJump} />);
    const button = screen.getByTestId("jump-button");
    expect(button).toHaveTextContent("Jump to first failure (#10)");
    fireEvent.click(button);
    expect(onJump).toHaveBeenCalledWith(10);
    expect(screen.getByTestId("jump-reason")).toHaveTextContent("first retry loop");
  });

  it("lets the user pick a single heuristic", () => {
    const onJump = vi.fn();
    render(<JumpToFailure failures={failures} onJump={onJump} />);
    fireEvent.change(screen.getByTestId("jump-select"), { target: { value: "first_error" } });
    expect(screen.getByTestId("jump-button")).toHaveTextContent("#14");
    fireEvent.click(screen.getByTestId("jump-button"));
    expect(onJump).toHaveBeenCalledWith(14);
  });

  it("is disabled when nothing fired", () => {
    render(<JumpToFailure failures={{ findings: [], earliest: null }} onJump={() => {}} />);
    expect(screen.getByTestId("jump-button")).toBeDisabled();
    expect(screen.getByTestId("jump-button")).toHaveTextContent("No failure found");
  });
});
