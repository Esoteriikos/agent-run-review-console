// Take the README screenshots from a running console.
//   node scripts/screenshots.mjs [base-url]      writes ../docs/*.png
import { chromium } from "@playwright/test";
import { fileURLToPath } from "node:url";

const base = process.argv[2] ?? "http://127.0.0.1:8000";
const out = (name) => fileURLToPath(new URL(`../../docs/${name}.png`, import.meta.url));

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });

await page.goto(base);
await page.getByTestId("run-table").waitFor();
await page.screenshot({ path: out("runs") });

await page.getByRole("link", { name: "07-ignored-result-jsonl", exact: true }).click();
await page.getByTestId("jump-button").click();
await page.getByTestId("step-finding").waitFor();
await page.screenshot({ path: out("run") });

await page.goto(base);
await page.getByLabel("select 01-clean-jsonl for comparison").check();
await page.getByLabel("select 05-retry-loop-jsonl for comparison").check();
await page.getByTestId("compare-button").click();
await page.getByTestId("compare-table").waitFor();
await page.screenshot({ path: out("compare") });

await browser.close();
