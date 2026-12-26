import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const manifest = JSON.parse(
  readFileSync(fileURLToPath(new URL("../../tests/fixtures/manifest.json", import.meta.url)), "utf-8"),
) as { runs: { file: string; planted: { heuristic: string; step_index: number } | null }[] };

const withFailure = manifest.runs.filter((r) => r.planted !== null);

test("open a sample run and jump to its likely failure", async ({ page }) => {
  const sample = withFailure.find((r) => r.file.startsWith("07-"))!;
  const name = sample.file.replace(/\.(json|jsonl)$/, "");
  await page.goto("/");
  await expect(page.getByTestId("run-table")).toBeVisible();
  await page.getByRole("link", { name, exact: true }).click();
  await expect(page.getByTestId("run-title")).toHaveText(name);
  await expect(page.getByTestId("timeline")).toBeVisible();
  await expect(page.getByTestId("inspector")).toContainText("Select a step");

  await page.getByTestId("jump-button").click();
  // The page goes to the model call that ignored the result, one step after the result itself.
  const seenAt = sample.planted!.step_index;
  const idx = seenAt + 1;
  await expect(page.getByTestId("inspector")).toContainText(`Step ${idx}`);
  await expect(page.getByTestId("inspector")).toContainText("ignored tool result");
  await expect(page.locator(`#step-row-${idx}`)).toHaveClass(/selected/);
  await expect(page).toHaveURL(new RegExp(`step=${idx}$`));
  // The list scrolls to the row; the page itself stays put.
  await expect(page.locator(`#step-row-${idx}`)).toBeInViewport();
  await expect(page.getByTestId("run-title")).toBeInViewport();

  await page.getByTestId("jump-evidence").click();
  await expect(page.getByTestId("inspector")).toContainText(`Step ${seenAt}`);
});

test("every sample run leads to the step the manifest names", async ({ page }) => {
  await page.goto("/");
  for (const r of withFailure) {
    const name = r.file.replace(/\.(json|jsonl)$/, "");
    await page.goto("/");
    await page.getByRole("link", { name, exact: true }).click();
    await expect(page.getByTestId("jump-button")).toBeEnabled();
    const seenAt = page.getByTestId("jump-evidence");
    await ((await seenAt.count()) ? seenAt : page.getByTestId("jump-button")).click();
    await expect(page.getByTestId("inspector")).toContainText(`Step ${r.planted!.step_index}:`);
  }
});

test("a run of 30,000 steps opens, jumps and compares", async ({ page, request }) => {
  const upload = async (changed: number) => {
    const lines = [JSON.stringify({ run: { id: `long-${changed}`, task: "Rename the settings module" } })];
    for (let n = 0; n < 10_000; n++) {
      const failed = n === 8_000 ? { status: "error", error: "FileNotFoundError: settings.py" } : {};
      lines.push(JSON.stringify({ kind: "model_call", name: "m", output: `Rename the settings module, part ${n}` }));
      lines.push(JSON.stringify({ kind: "tool_call", name: "edit", input: { path: `${n}.py` } }));
      lines.push(JSON.stringify({ kind: "tool_result", name: "edit", output: n === changed ? "nothing to do" : `edited part ${n}`, ...failed }));
    }
    const res = await request.post("/api/runs", { data: Buffer.from(lines.join("\n")), params: { name: `long-${changed}` } });
    expect(res.status()).toBe(201);
  };
  await upload(-1);
  await upload(5_000);

  await page.goto("/#/runs/long--1");
  await page.getByTestId("jump-button").click();
  await expect(page.getByTestId("inspector")).toContainText("Step 24000:");
  await expect(page.locator("#step-row-24000")).toBeInViewport();
  expect(await page.locator("*").count()).toBeLessThan(15_000);
  // Rows are placed by number, so their real height has to be the one the list counts with.
  expect((await page.locator("#step-row-24000").boundingBox())!.height).toBe(36);

  await page.goto("/#/compare/long--1/long-5000");
  await expect(page.getByTestId("compare-summary")).toContainText("same 29999");
  await page.getByTestId("first-difference").click();
  await expect(page.locator("#pair-15002")).toBeInViewport();
  expect((await page.locator("#pair-15002").boundingBox())!.height).toBe(56);
});

test("compare two runs side by side", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("select 01-clean-jsonl for comparison").check();
  await page.getByLabel("select 05-retry-loop-jsonl for comparison").check();
  await page.getByTestId("compare-button").click();
  await expect(page.getByTestId("compare-summary")).toContainText("similarity");
  await expect(page.getByTestId("compare-table").locator("tbody tr").first()).toBeVisible();
  await expect(page.getByTestId("compare-summary")).toContainText("B likely fails at #39");
  await page.getByTestId("first-difference").click();
  await expect(page.locator("tr.selected")).toHaveCount(1);
});
