import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const noSideScroll = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

async function ready(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/", { waitUntil: "networkidle" });
  return errors;
}

for (const width of [390, 1440]) {
  test.describe(`at ${width} px`, () => {
    test.use({ viewport: { width, height: 900 } });

    test("no horizontal scroll, also with every table open, and no console errors", async ({ page }) => {
      const errors = await ready(page);
      expect(await noSideScroll(page)).toBe(0);
      for (const summary of await page.locator("summary").all()) await summary.click();
      expect(await noSideScroll(page)).toBe(0);
      expect(errors).toEqual([]);
    });

    test("axe finds no serious or critical issue", async ({ page }) => {
      await ready(page);
      for (const summary of await page.locator("summary").all()) await summary.click();
      const { violations } = await new AxeBuilder({ page }).analyze();
      console.log(`axe at ${width} px: ${violations.length} violations`, violations.map((v) => `${v.impact} ${v.id}`));
      expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
    });
  });
}

for (const width of [390, 1440]) {
  test(`map tiles are all the same square at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await ready(page);
    const sizes = await page.locator("#states .tile").evaluateAll((tiles) => tiles.map((t) => [t.clientWidth, t.clientHeight]));
    const all = sizes.flat();
    expect(Math.max(...all) - Math.min(...all)).toBeLessThanOrEqual(1);
    expect(Math.min(...all)).toBeGreaterThanOrEqual(24);
  });
}

for (const [width, shown] of [[390, false], [767, false], [768, true], [1440, true]] as const) {
  test(`end-of-line labels are ${shown ? "shown" : "hidden"} at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await ready(page);
    const labels = page.locator("#curves .end-label");
    await expect(labels).toHaveCount(3);
    for (const label of await labels.all()) await expect(label).toBeVisible({ visible: shown });
    await expect(page.locator("#curves .legend")).toBeVisible();
    if (!shown) return;
    const boxes = await Promise.all((await labels.all()).map(async (l) => (await l.boundingBox())!));
    const card = (await page.locator("#curves").boundingBox())!;
    for (const [i, a] of boxes.entries()) {
      expect(a.x + a.width).toBeLessThanOrEqual(card.x + card.width);
      for (const b of boxes.slice(i + 1)) {
        expect(a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height).toBe(false);
      }
    }
    expect(await noSideScroll(page)).toBe(0);
  });
}

test("four charts, each with a title, a subtitle and a table", async ({ page }) => {
  await ready(page);
  const figures = page.locator("section.figure");
  await expect(figures).toHaveCount(4);
  for (const figure of await figures.all()) {
    await expect(figure.locator("h2")).not.toBeEmpty();
    await expect(figure.locator(".subtitle")).not.toBeEmpty();
    await expect(figure.locator("table")).toBeHidden();
    await figure.locator("summary").focus();
    await page.keyboard.press("Enter");
    await expect(figure.locator("table")).toBeVisible();
  }
});

test("curves: hover highlights, legend isolates, slider works from the keyboard", async ({ page }) => {
  await ready(page);
  const box = (await page.getByTestId("curve-area").boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.1);
  await expect(page.locator("#curves .readout")).toContainText("2007");
  const button = page.locator("#curves .legend button", { hasText: "2013" });
  await button.focus();
  await page.keyboard.press("Enter");
  await expect(button).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("#curves .readout")).toContainText("2013");
  await expect(page.locator('#curves path[data-vintage="2007"]')).toHaveAttribute("opacity", "0.25");
  const slider = page.locator('#curves input[type="range"]');
  await slider.focus();
  await page.keyboard.press("ArrowRight");
  await expect(slider).toHaveValue(/\d+/);
});

test("map: arrow keys move and read out a state", async ({ page }) => {
  await ready(page);
  const first = page.locator('#states .tile[tabindex="0"]');
  await expect(first).toHaveCount(1);
  await first.focus();
  const before = await page.locator("#states .readout").innerText();
  await page.keyboard.press("ArrowDown");
  await expect(page.locator("#states .readout")).not.toHaveText(before);
});

test.describe("touch at 390 px", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test("tap works on the curves, the map and the period toggle", async ({ page }) => {
    await ready(page);
    const area = page.getByTestId("curve-area");
    await area.scrollIntoViewIfNeeded();
    const box = (await area.boundingBox())!;
    await page.touchscreen.tap(box.x + box.width * 0.5, box.y + box.height * 0.1);
    await expect(page.locator("#curves .readout")).toContainText("had defaulted");
    await page.locator("#states .tile", { hasText: "NV" }).tap();
    await expect(page.locator("#states .readout")).toContainText("Nevada");
    await expect(page.locator("#rolls .panel-0")).toBeVisible();
    await expect(page.locator("#rolls .panel-1")).toBeHidden();
    await page.locator("#rolls label", { hasText: "2014-2018" }).tap();
    await expect(page.locator("#rolls .panel-1")).toBeVisible();
    await expect(page.locator("#rolls .panel-0")).toBeHidden();
  });
});

test("reduced motion removes transitions", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await ready(page);
  expect(await page.locator("#curves path[data-vintage]").first().evaluate((el) => getComputedStyle(el).transitionDuration)).toBe("0s");
});

test("social preview tags point at a 1200x630 image", async ({ page, request }) => {
  await ready(page);
  await expect(page.locator('meta[property="og:image"]')).toHaveAttribute("content", /^https:\/\/.+\/og\.png$/);
  const png = await (await request.get("/og.png")).body();
  expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1200, 630]);
});
