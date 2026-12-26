import { fmtDuration, fmtTokens, pretty } from "./format";

describe("format helpers", () => {
  it("formats durations by magnitude", () => {
    expect(fmtDuration(0)).toBe("0 ms");
    expect(fmtDuration(850)).toBe("850 ms");
    expect(fmtDuration(2345)).toBe("2.35 s");
    expect(fmtDuration(12_345)).toBe("12.3 s");
    expect(fmtDuration(65_000)).toBe("1m 05s");
    expect(fmtDuration(-1)).toBe("–");
  });

  it("formats token counts", () => {
    expect(fmtTokens(0)).toBe("0");
    expect(fmtTokens(999)).toBe("999");
    expect(fmtTokens(4321)).toBe("4.3k");
    expect(fmtTokens(250_000)).toBe("250k");
  });

  it("pretty-prints JSON and leaves strings alone", () => {
    expect(pretty("hello")).toBe("hello");
    expect(pretty({ a: 1 })).toBe('{\n  "a": 1\n}');
    expect(pretty(null)).toBe("");
  });
});
