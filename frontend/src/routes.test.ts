import { hrefFor, parseHash } from "./routes";

describe("hash routes", () => {
  it("parses the three views", () => {
    expect(parseHash("")).toEqual({ view: "list" });
    expect(parseHash("#/")).toEqual({ view: "list" });
    expect(parseHash("#/runs/abc")).toEqual({ view: "run", id: "abc", step: null });
    expect(parseHash("#/runs/abc?step=12")).toEqual({ view: "run", id: "abc", step: 12 });
    expect(parseHash("#/runs/a%2Fb?step=x")).toEqual({ view: "run", id: "a/b", step: null });
    expect(parseHash("#/compare/a/b")).toEqual({ view: "compare", a: "a", b: "b" });
    expect(parseHash("#/compare/a")).toEqual({ view: "list" });
  });

  it("round-trips through hrefFor", () => {
    for (const r of [
      { view: "list" } as const,
      { view: "run", id: "x y", step: 3 } as const,
      { view: "run", id: "x", step: null } as const,
      { view: "compare", a: "p", b: "q" } as const,
    ]) {
      expect(parseHash(hrefFor(r))).toEqual(r);
    }
  });
});
