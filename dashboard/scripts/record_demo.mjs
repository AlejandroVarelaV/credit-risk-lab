// Records a walk through the exported site with Playwright's own video recorder (its bundled ffmpeg encodes VP8 into WebM).
// Usage: node scripts/record_demo.mjs <base url> <output directory>   (the site must be served, for example with `npm run serve`)
import { mkdirSync, renameSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const [base = "http://127.0.0.1:4173", outDir = "../data/tmp"] = process.argv.slice(2);
mkdirSync(outDir, { recursive: true });
const size = { width: 1280, height: 720 };
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: size, recordVideo: { dir: outDir, size } });
const page = await context.newPage();
const pause = (s) => page.waitForTimeout(s * 1000);

/** Scroll down in small wheel steps so the video shows the movement. */
async function scrollBy(total, seconds) {
  const steps = Math.ceil(seconds * 10);
  for (let i = 0; i < steps; i++) {
    await page.mouse.wheel(0, total / steps);
    await pause(0.1);
  }
}

// 1. the summary: the headline, the waterfall, the two sliders over the precomputed grid
await page.goto(`${base}/`, { waitUntil: "networkidle" });
await pause(6);
await page.locator("#what-if").scrollIntoViewIfNeeded();
await pause(2);
const sliders = page.locator('#what-if input[type="range"]');
for (const [i, keys] of [[0, 4], [1, 4]]) {
  await sliders.nth(i).focus();
  for (let k = 0; k < keys; k++) {
    await page.keyboard.press("ArrowRight");
    await pause(0.8);
  }
}
await pause(3);
await sliders.nth(0).focus();
await page.keyboard.press("Home");
await sliders.nth(1).focus();
await page.keyboard.press("Home");
await pause(2);

// 2. the models: scorecard, calibration, LGD
await page.locator('nav[aria-label="Pages"] a', { hasText: "Models" }).click();
await page.waitForLoadState("networkidle");
await pause(4);
await scrollBy(5200, 20);
await pause(2);

// 3. the data: curves, the state map (hover), vintages
await page.locator('nav[aria-label="Pages"] a', { hasText: "Data" }).click();
await page.waitForLoadState("networkidle");
await pause(4);
await page.locator("#states").scrollIntoViewIfNeeded();
await pause(2);
for (const state of ["Nevada", "Florida", "Texas", "Ohio"]) {
  await page.locator(`#states .tile[aria-label^="${state}"]`).hover();
  await pause(1.8);
}
await scrollBy(1800, 10);
await pause(3);

// 4. back to the summary
await page.locator('nav[aria-label="Pages"] a', { hasText: "Summary" }).click();
await page.waitForLoadState("networkidle");
await pause(4);

const video = page.video();
await context.close();
const written = await video.path();
renameSync(written, join(outDir, "credit_risk_lab_demo.webm"));
await browser.close();
console.log(`wrote ${join(outDir, "credit_risk_lab_demo.webm")}`);
