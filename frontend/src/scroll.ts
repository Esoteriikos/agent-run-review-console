/**
 * Scroll the `.step-list` that holds rows named `<prefix><index>` so that one is visible,
 * a third of the way down. Unlike `scrollIntoView` this never moves the page, so the header
 * stays on screen. A long list only draws the rows in view, so a row that is not there yet
 * is found by its position.
 */
export function revealRow(prefix: string, index: number): void {
  const row = document.getElementById(`${prefix}${index}`);
  const box = row?.closest(".step-list") ?? document.querySelector(`.step-list[data-rows="${prefix}"]`);
  if (!box) return;
  const b = box.getBoundingClientRect();
  if (!row) {
    box.scrollTop = index * Number(box.getAttribute("data-row-height")) - b.height / 3;
    return;
  }
  const r = row.getBoundingClientRect();
  if (r.top >= b.top && r.bottom <= b.bottom) return;
  box.scrollTop += r.top - b.top - b.height / 3;
}
