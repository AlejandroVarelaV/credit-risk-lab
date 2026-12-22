// Prints reports/validation_report.html to reports/validation_report.pdf (light theme, A4). Usage: node scripts/print_report.mjs
import { chromium } from "@playwright/test";
import { statSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const src = resolve(root, "reports", "validation_report.html");
const out = resolve(root, "reports", "validation_report.pdf");
const browser = await chromium.launch();
const page = await browser.newPage({ colorScheme: "light" });
await page.goto(`file://${src}`);
await page.emulateMedia({ media: "print", colorScheme: "light" });
await page.pdf({ path: out, format: "A4", printBackground: true, margin: { top: "14mm", bottom: "14mm", left: "12mm", right: "12mm" }, displayHeaderFooter: true,
  headerTemplate: "<span></span>", footerTemplate: '<div style="font-size:8px;width:100%;text-align:center;color:#4a5a50"><span class="pageNumber"></span> / <span class="totalPages"></span></div>' });
await browser.close();
console.log(`wrote ${out} (${(statSync(out).size / 1e6).toFixed(2)} MB)`);
