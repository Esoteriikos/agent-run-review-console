// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import RunView from "./RunView";
import sample from "../../test/run-07.json";
import type { Run } from "../api";

const run = sample as unknown as Run;

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, api: { ...actual.api, getRun: vi.fn(async () => run) } };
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
    expect(screen.getByTestId("inspector")).toHaveTextContent("Step 33");
    expect(screen.getByTestId("inspector")).toHaveTextContent("does not mention it");
    expect(document.getElementById("step-row-33")!.classList.contains("selected")).toBe(true);
    expect(window.location.hash).toBe(`#/runs/${encodeURIComponent(run.id)}?step=33`);
  });

  it("opens the step from the URL", async () => {
    render(<RunView id={run.id} initialStep={3} />);
    await waitFor(() => expect(screen.getByTestId("inspector")).toHaveTextContent("Step 3"));
    expect(document.getElementById("step-row-3")!.classList.contains("selected")).toBe(true);
  });
});
