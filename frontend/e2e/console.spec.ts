import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const manifest = JSON.parse(
  readFileSync(fileURLToPath(new URL("../../tests/fixtures/manifest.json", import.meta.url)), "utf-8"),
) as { runs: { file: string; planted: { heuristic: string; step_index: number } | null }[] };

const withFailure = manifest.runs.filter((r) => r.planted !== null);

test("open a sample run and jump to its first failure", async ({ page }) => {
  const sample = withFailure.find((r) => r.file.startsWith("07-"))!;
  const name = sample.file.replace(/\.(json|jsonl)$/, "");
  await page.goto("/");
  await expect(page.getByTestId("run-table")).toBeVisible();
  await page.getByRole("link", { name, exact: true }).click();
  await expect(page.getByTestId("run-title")).toHaveText(name);
  await expect(page.getByTestId("timeline")).toBeVisible();
  await expect(page.getByTestId("inspector")).toContainText("Select a step");

  await page.getByTestId("jump-button").click();
  const idx = sample.planted!.step_index;
  await expect(page.getByTestId("inspector")).toContainText(`Step ${idx}`);
  await expect(page.getByTestId("inspector")).toContainText("first ignored tool result");
  await expect(page.locator(`#step-row-${idx}`)).toHaveClass(/selected/);
  await expect(page).toHaveURL(new RegExp(`step=${idx}$`));
  // The list scrolls to the row; the page itself stays put.
  await expect(page.locator(`#step-row-${idx}`)).toBeInViewport();
  await expect(page.getByTestId("run-title")).toBeInViewport();
});

test("every sample run jumps to the step the manifest names", async ({ page }) => {
  await page.goto("/");
  for (const r of withFailure) {
    const name = r.file.replace(/\.(json|jsonl)$/, "");
    await page.goto("/");
    await page.getByRole("link", { name, exact: true }).click();
    await expect(page.getByTestId("jump-button")).toHaveText(`Jump to first failure (#${r.planted!.step_index})`);
  }
});

test("compare two runs side by side", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("select 01-clean-jsonl for comparison").check();
  await page.getByLabel("select 05-retry-loop-jsonl for comparison").check();
  await page.getByTestId("compare-button").click();
  await expect(page.getByTestId("compare-summary")).toContainText("similarity");
  await expect(page.getByTestId("compare-table").locator("tbody tr").first()).toBeVisible();
  await expect(page.getByTestId("compare-summary")).toContainText("B fails first at #37");
  await page.getByTestId("first-difference").click();
  await expect(page.locator("tr.selected")).toHaveCount(1);
});
