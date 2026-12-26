// @vitest-environment jsdom
import { revealRow } from "./scroll";

function setup(rowTop: number) {
  document.body.innerHTML = '<div class="step-list"><table><tbody><tr id="row"></tr></tbody></table></div>';
  const box = document.querySelector(".step-list")!;
  const row = document.getElementById("row")!;
  box.getBoundingClientRect = () => ({ top: 100, bottom: 400, height: 300 }) as DOMRect;
  row.getBoundingClientRect = () => ({ top: rowTop, bottom: rowTop + 30 }) as DOMRect;
  return box;
}

describe("revealRow", () => {
  it("scrolls the list when the row is outside it", () => {
    const box = setup(900);
    revealRow("row");
    expect(box.scrollTop).toBe(700); // 900 - 100 - 300 / 3
  });

  it("leaves the list alone when the row is visible or missing", () => {
    const box = setup(200);
    revealRow("row");
    revealRow("nope");
    expect(box.scrollTop).toBe(0);
  });
});
