/**
 * Scroll the enclosing `.step-list` so the row is visible, a third of the way down.
 * Unlike `scrollIntoView` this never moves the page, so the header stays on screen.
 */
export function revealRow(rowId: string): void {
  const row = document.getElementById(rowId);
  const box = row?.closest(".step-list");
  if (!row || !box) return;
  const r = row.getBoundingClientRect();
  const b = box.getBoundingClientRect();
  if (r.top >= b.top && r.bottom <= b.bottom) return;
  box.scrollTop += r.top - b.top - b.height / 3;
}
