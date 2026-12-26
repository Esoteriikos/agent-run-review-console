import { diffStats, lineDiff } from "./diff";

describe("lineDiff", () => {
  it("returns all-same for identical text", () => {
    const ops = lineDiff("a\nb\nc", "a\nb\nc");
    expect(ops.every((o) => o.op === "same")).toBe(true);
    expect(ops).toHaveLength(3);
  });

  it("marks inserted and removed lines", () => {
    const ops = lineDiff("import logging\n\ndef f():\n    return 1", "import logging\nimport yaml\n\ndef f():\n    return 2");
    expect(ops).toEqual([
      { op: "same", text: "import logging" },
      { op: "add", text: "import yaml" },
      { op: "same", text: "" },
      { op: "same", text: "def f():" },
      { op: "del", text: "    return 1" },
      { op: "add", text: "    return 2" },
    ]);
    expect(diffStats(ops)).toEqual({ added: 2, removed: 1 });
  });

  it("handles empty sides", () => {
    expect(lineDiff("", "x\ny")).toEqual([
      { op: "del", text: "" },
      { op: "add", text: "x" },
      { op: "add", text: "y" },
    ]);
    expect(lineDiff("x", "")).toEqual([
      { op: "del", text: "x" },
      { op: "add", text: "" },
    ]);
  });
});
