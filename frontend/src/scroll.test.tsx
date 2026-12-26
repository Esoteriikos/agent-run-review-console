// @vitest-environment jsdom
import { revealRow } from "./scroll";

function setup(rowTop: number) {
  document.body.innerHTML =
    '<div class="step-list" data-rows="row-" data-row-height="36"><table><tbody><tr id="row-4"></tr></tbody></table></div>';
  const box = document.querySelector(".step-list")!;
  const row = document.getElementById("row-4")!;
  box.getBoundingClientRect = () => ({ top: 100, bottom: 400, height: 300 }) as DOMRect;
  row.getBoundingClientRect = () => ({ top: rowTop, bottom: rowTop + 30 }) as DOMRect;
  return box;
}

describe("revealRow", () => {
  it("scrolls the list when the row is outside it", () => {
    const box = setup(900);
    revealRow("row-", 4);
    expect(box.scrollTop).toBe(700); // 900 - 100 - 300 / 3
  });

  it("leaves the list alone when the row is visible or the list is missing", () => {
    const box = setup(200);
    revealRow("row-", 4);
    revealRow("other-", 4);
    expect(box.scrollTop).toBe(0);
  });

  it("goes to the place of a row that is not drawn", () => {
    const box = setup(200);
    revealRow("row-", 40_000);
    expect(box.scrollTop).toBe(40_000 * 36 - 100);
  });
});
