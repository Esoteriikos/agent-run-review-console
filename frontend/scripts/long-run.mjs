// Time a long run in the page. study/load.py calls this.
//   node scripts/long-run.mjs <base-url> <run-id> [other-run-id]
import { chromium } from "@playwright/test";

const [base, run, other] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });
page.setDefaultTimeout(180_000);
const cdp = await page.context().newCDPSession(page);
await cdp.send("Performance.enable");

/** Milliseconds until `ready` holds and the browser has painted it. */
async function time(action, ready) {
  const start = Date.now();
  await action();
  await page.waitForFunction(ready, null, { polling: "raf" });
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  return Date.now() - start;
}

const out = { browser: browser.version() };
await page.goto(base);
out.open_ms = await time(
  () => page.evaluate((id) => (location.hash = `#/runs/${encodeURIComponent(id)}`), run),
  () => document.querySelector('[id="step-row-0"]') !== null,
);
out.elements = await page.evaluate(() => document.querySelectorAll("*").length);
out.jump_ms = await time(
  () => page.evaluate(() => document.querySelector('[data-testid="jump-button"]').click()),
  () => {
    const row = document.querySelector("tr.selected");
    return row && /Step \d+:/.test(document.querySelector('[data-testid="inspector"]').textContent);
  },
);
const { metrics } = await cdp.send("Performance.getMetrics");
out.heap_mb = Math.round(metrics.find((m) => m.name === "JSHeapUsedSize").value / 1e6);
if (other) {
  await page.goto("about:blank");
  await page.goto(base);
  out.compare_ms = await time(
    () =>
      page.evaluate(
        ([a, b]) => (location.hash = `#/compare/${encodeURIComponent(a)}/${encodeURIComponent(b)}`),
        [run, other],
      ),
    () => document.querySelector('[id^="pair-"]') !== null,
  );
}
await browser.close();
console.log(JSON.stringify(out));
