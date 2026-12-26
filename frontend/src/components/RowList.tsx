import type { ReactNode } from "react";
import { useState } from "react";

/** Up to this many rows are all drawn, so the browser's own search finds them. */
export const DRAW_ALL = 500;
const MARGIN = 15;

export interface RowListProps {
  /** Rows are expected to carry the id `<prefix><index>`, for `revealRow`. */
  prefix: string;
  count: number;
  /** Height of one row in a long list, in pixels. */
  rowHeight: number;
  head: ReactNode;
  row: (index: number) => ReactNode;
  testId: string;
  className?: string;
  maxHeight?: string;
}

/** A scrolling table that draws only the rows in view when there are many. */
export default function RowList({ prefix, count, rowHeight, head, row, testId, className = "", maxHeight }: RowListProps) {
  const [view, setView] = useState({ top: 0, height: 900 });
  const long = count > DRAW_ALL;
  const drawn = Math.ceil(view.height / rowHeight) + 2 * MARGIN;
  const first = long ? Math.max(0, Math.min(count - drawn, Math.floor(view.top / rowHeight) - MARGIN)) : 0;
  const last = long ? Math.min(count, first + drawn) : count;
  const gap = (rows: number) => rows > 0 && <tr aria-hidden className="gap" style={{ height: rows * rowHeight }} />;
  return (
    <div
      className={`step-list ${className}${long ? " long" : ""}`}
      style={{ maxHeight }}
      data-rows={prefix}
      data-row-height={rowHeight}
      data-testid={testId}
      onScroll={(e) => long && setView({ top: e.currentTarget.scrollTop, height: e.currentTarget.clientHeight })}
    >
      <table className="grid" aria-rowcount={count} style={{ "--row-height": `${rowHeight}px` } as React.CSSProperties}>
        <thead>{head}</thead>
        <tbody>
          {gap(first)}
          {Array.from({ length: last - first }, (_, i) => row(first + i))}
          {gap(count - last)}
        </tbody>
      </table>
    </div>
  );
}
