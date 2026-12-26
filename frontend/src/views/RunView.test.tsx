// @vitest-environment jsdom
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import RunView from "./RunView";
import sample from "../../test/run-07.json";
import type { Run, Step } from "../api";
import { api } from "../api";

const run = sample as unknown as Run;

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, api: { ...actual.api, getRun: vi.fn(async () => run), getStep: vi.fn(async (_: string, i: number) => run.steps[i]) } };
});

describe("RunView", () => {
  beforeEach(() => {
    window.location.hash = "";
  });

  it("loads the run and jumps to the likely failure", async () => {
    render(<RunView id={run.id} initialStep={null} />);
    await waitFor(() => expect(screen.getByTestId("run-title")).toHaveTextContent(run.name));
    expect(screen.getByTestId("step-list").querySelectorAll("tbody tr")).toHaveLength(run.steps.length);
    expect(screen.getByTestId("inspector")).toHaveTextContent("Select a step");
    fireEvent.click(screen.getByTestId("jump-button"));
    await waitFor(() => expect(screen.getByTestId("inspector")).toHaveTextContent("Step 33"));
    expect(screen.getByTestId("inspector")).toHaveTextContent("does not mention it");
    expect(document.getElementById("step-row-33")!.classList.contains("selected")).toBe(true);
    expect(window.location.hash).toBe(`#/runs/${encodeURIComponent(run.id)}?step=33`);
  });

  it("shows the last step picked when an earlier answer arrives late", async () => {
    let answerFirst = (_: Step) => {};
    vi.mocked(api.getStep).mockImplementationOnce(() => new Promise((resolve) => (answerFirst = resolve)));
    render(<RunView id={run.id} initialStep={3} />);
    await waitFor(() => expect(screen.getByTestId("inspector")).toHaveTextContent("Loading step 3"));
    fireEvent.click(document.getElementById("step-row-5")!);
    await waitFor(() => expect(screen.getByTestId("inspector")).toHaveTextContent("Step 5:"));
    await act(async () => answerFirst(run.steps[3] as Step));
    expect(screen.getByTestId("inspector")).toHaveTextContent("Step 5:");
  });

  it("opens the step from the URL", async () => {
    render(<RunView id={run.id} initialStep={3} />);
    await waitFor(() => expect(screen.getByTestId("inspector")).toHaveTextContent("Step 3"));
    expect(document.getElementById("step-row-3")!.classList.contains("selected")).toBe(true);
  });
});
