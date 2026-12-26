// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { revealRow } from "../scroll";
import RowList, { DRAW_ALL } from "./RowList";

const list = (count: number) => (
  <RowList
    prefix="r-"
    testId="list"
    count={count}
    rowHeight={36}
    head={null}
    row={(i) => (
      <tr key={i} id={`r-${i}`}>
        <td>{i}</td>
      </tr>
    )}
  />
);
const rows = () => screen.getByTestId("list").querySelectorAll("tr[id]");

describe("RowList", () => {
  it("draws every row of a short list", () => {
    render(list(DRAW_ALL));
    expect(rows()).toHaveLength(DRAW_ALL);
  });

  it("draws the rows around the scroll position of a long list", () => {
    render(list(50_000));
    expect(rows().length).toBeLessThan(100);
    expect(document.getElementById("r-0")).not.toBeNull();
    revealRow("r-", 40_000);
    fireEvent.scroll(screen.getByTestId("list"));
    expect(document.getElementById("r-40000")).not.toBeNull();
    expect(document.getElementById("r-0")).toBeNull();
    const heights = [...screen.getByTestId("list").querySelectorAll<HTMLElement>("tr.gap")].map((g) => parseInt(g.style.height));
    expect(heights.reduce((a, b) => a + b) + rows().length * 36).toBe(50_000 * 36);
  });

  it("draws the end of the list when scrolled past it", () => {
    render(list(1000));
    const box = screen.getByTestId("list");
    box.scrollTop = 10_000_000;
    fireEvent.scroll(box);
    expect(document.getElementById("r-999")).not.toBeNull();
  });
});
