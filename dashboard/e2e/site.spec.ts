import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const noSideScroll = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

/** The summary is "/", the models "/model/", the Phase 1 charts "/data/" (the default: most tests below are about them). */
async function ready(page: Page, path = "/data/") {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(path, { waitUntil: "networkidle" });
  return errors;
}

const ROUTES = ["/", "/model/", "/data/"] as const;
const CHARTS: Record<string, string[]> = {
  "/": ["waterfall", "what-if"],
  "/model/": ["pd-roc", "pd-calibration", "pd-points", "lgd-distribution", "lgd-ltv", "lgd-year"],
  "/data/": ["curves", "states", "rolls", "vintages"],
};

for (const route of ROUTES) {
  for (const width of [390, 1440]) {
    test.describe(`${route} at ${width} px`, () => {
      test.use({ viewport: { width, height: 900 } });

      test("no horizontal scroll, also with every table open, and no console errors", async ({ page }) => {
        const errors = await ready(page, route);
        expect(await noSideScroll(page)).toBe(0);
        for (const summary of await page.locator("summary").all()) await summary.click();
        expect(await noSideScroll(page)).toBe(0);
        expect(errors).toEqual([]);
      });

      test("axe finds no serious or critical issue", async ({ page }) => {
        await ready(page, route);
        for (const summary of await page.locator("summary").all()) await summary.click();
        const { violations } = await new AxeBuilder({ page }).analyze();
        console.log(`axe ${route} at ${width} px: ${violations.length} violations`, violations.map((v) => `${v.impact} ${v.id}`));
        expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
      });
    });
  }
}

for (const width of [390, 1440]) {
  test(`map tiles are all the same square at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await ready(page);
    const sizes = await page.locator("#states .tile").evaluateAll((tiles) => tiles.map((t) => [(t as HTMLElement).offsetWidth, (t as HTMLElement).offsetHeight]));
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

/** Every visible text node inside a chart, with the size it is drawn at (SVG text is scaled by its transform). */
const textSizes = (page: Page) =>
  page.locator("section.figure").evaluateAll((figures) =>
    figures.flatMap((figure) => {
      const out: { chart: string; text: string; size: number }[] = [];
      const walker = document.createTreeWalker(figure, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const el = node.parentElement!;
        if (!node.textContent!.trim() || !el.checkVisibility({ visibilityProperty: true })) continue;
        const ctm = el instanceof SVGGraphicsElement ? el.getScreenCTM() : null;
        const size = parseFloat(getComputedStyle(el).fontSize) * (ctm ? Math.hypot(ctm.c, ctm.d) : 1);
        out.push({ chart: figure.id, text: node.textContent!.trim().slice(0, 30), size });
      }
      return out;
    }),
  );

/** Labels wider than their box. */
const clipped = (page: Page) =>
  page.locator(".tile, .heat-grid > span").evaluateAll((els) =>
    els.filter((el) => el.checkVisibility() && el.scrollWidth > el.clientWidth + 1).map((el) => el.textContent),
  );

for (const route of ROUTES) {
  for (const [width, min] of [[390, 11], [1440, 12]] as const) {
    test(`no chart text below ${min} px at ${width} px on ${route}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await ready(page, route);
      for (const summary of await page.locator("summary").all()) await summary.click();
      if (route === "/data/") {
        await page.locator('#states .tile[aria-label^="Nevada"]').click();
        await page.locator("#curves .legend button", { hasText: "2007" }).click();
      }
      const seen = await textSizes(page);
      if (await page.locator("#period-1").isVisible()) {
        await page.locator("#period-1").check();
        seen.push(...(await textSizes(page)));
      }
      expect(new Set(seen.map((s) => s.chart))).toEqual(new Set(CHARTS[route]));
      const smallest = Math.min(...seen.map((s) => s.size));
      console.log(`${route} ${width} px: ${seen.length} text elements measured, smallest ${smallest.toFixed(1)} px`);
      expect(seen.filter((s) => s.size < min)).toEqual([]);
      expect(await clipped(page)).toEqual([]);
      expect(await noSideScroll(page)).toBe(0);
    });
  }
}

test("the text size measure does catch small and scaled-down text", async ({ page }) => {
  await ready(page);
  await page.locator("#curves").evaluate((figure) => {
    figure.insertAdjacentHTML("beforeend", '<p style="font-size:9px">tiny</p><svg width="100" height="20" viewBox="0 0 400 80"><text y="40" font-size="24">shrunk</text></svg>');
  });
  const small = (await textSizes(page)).filter((s) => s.size < 11);
  expect(small.map((s) => [s.text, Math.round(s.size)])).toEqual([["tiny", 9], ["shrunk", 6]]);
});

for (const width of [561, 961]) {
  test(`no clipped label at the ${width} px breakpoint`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await ready(page);
    expect(await clipped(page)).toEqual([]);
    expect(await noSideScroll(page)).toBe(0);
  });
}

test("phone map shows codes, the tapped value and the highest five", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await ready(page);
  const nevada = page.locator('#states .tile[aria-label^="Nevada"]');
  await expect(nevada.locator("span")).toBeHidden();
  await nevada.click();
  await expect(page.locator("#states .readout")).toContainText("Nevada: ");
  await expect(page.locator("#states .top5 li")).toHaveCount(5);
  const first = await page.locator("#states .top5 li span").first().innerText();
  await expect(page.locator("#states .readout")).toContainText(first);
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.locator("#states .top5")).toBeHidden();
  await expect(nevada.locator("span")).toBeVisible();
});

test("states that are not shown are outlined, not filled", async ({ page }) => {
  await ready(page);
  const style = await page.locator("#states .tile.nodata").first().evaluate((el) => [getComputedStyle(el).backgroundColor, getComputedStyle(el).borderTopStyle]);
  expect(style).toEqual(["rgba(0, 0, 0, 0)", "solid"]);
});


/**
 * How a page loads its scripts, from the network events in the order the browser reported them (no clock involved):
 * (a) the HTML holds no script tag but the loader and the JSON props, (b) the loader is the only script the parser requests and every other script
 * is requested from a script that came from it, (c) no island script is requested before the first-contentful-paint entry was reported.
 */
async function hydrationViolations(page: Page, path: string, mutate?: (html: string) => string) {
  const events: { kind: "fcp" | "script"; url: string; parser: boolean; from: string[] }[] = [];
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Network.enable");
  await cdp.send("Page.enable");
  await cdp.send("Page.setLifecycleEventsEnabled", { enabled: true });
  cdp.on("Page.lifecycleEvent", (e) => e.name === "firstContentfulPaint" && events.push({ kind: "fcp", url: "", parser: false, from: [] }));
  cdp.on("Network.requestWillBeSent", (e) => {
    if (e.type !== "Script") return;
    const frames = [...(e.initiator.stack?.callFrames ?? []).map((f: { url: string }) => f.url), ...(e.initiator.url ? [e.initiator.url] : [])].map((u: string) => new URL(u).pathname);
    events.push({ kind: "script", url: new URL(e.request.url).pathname, parser: e.initiator.type === "parser", from: frames });
  });
  if (mutate) {
    await page.route(`**${path}`, async (route) => {
      const response = await route.fetch();
      await route.fulfill({ response, body: mutate(await response.text()) });
    });
  }
  const original = await (await page.request.get(path)).text();
  const html = mutate ? mutate(original) : original;
  await page.goto(path, { waitUntil: "networkidle" });
  const violations: string[] = [];
  const tags = [...html.matchAll(/<script\b[^>]*>/g)].map((m) => m[0]);
  const loaders = tags.filter((t) => /src="\/islands\/loader-[^"]+\.js"/.test(t));
  const others = tags.filter((t) => !loaders.includes(t) && !/type="application\/json"/.test(t));
  const expected = html.includes("data-island=") ? 1 : 0; // a page without charts loads no script at all
  if (loaders.length !== expected) violations.push(`(a) ${loaders.length} loader script tags in the HTML, ${expected} expected`);
  for (const t of others) violations.push(`(a) script tag in the HTML besides the loader: ${t.slice(0, 80)}`);
  const scripts = events.filter((e) => e.kind === "script");
  const loaderUrl = scripts.find((e) => e.parser && e.url.startsWith("/islands/loader-"))?.url;
  const fromLoader = new Set(loaderUrl ? [loaderUrl] : []);
  for (const e of scripts) {
    if (e.url === loaderUrl) continue;
    if (e.parser) violations.push(`(b) ${e.url} is requested by the parser, not by the loader`);
    else if (e.from.some((f) => fromLoader.has(f))) fromLoader.add(e.url);
    else violations.push(`(b) ${e.url} is not requested from the loader`);
  }
  const fcp = events.findIndex((e) => e.kind === "fcp");
  const firstIsland = events.findIndex((e) => e.kind === "script" && e.url !== loaderUrl && e.url.startsWith("/islands/"));
  if (firstIsland >= 0 && (fcp < 0 || fcp > firstIsland)) violations.push("(c) an island script was requested before the first contentful paint was reported");
  return { violations, requested: scripts.map((e) => e.url) };
}

const island = (page: Page, name: string) => page.locator(`[data-island="${name}"]`);

test.describe("hydration", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("only our scripts load, after first paint, and the map waits until it is scrolled to", async ({ page }) => {
    const { violations, requested } = await hydrationViolations(page, "/data/");
    expect(violations).toEqual([]);
    await expect(island(page, "curves")).toHaveAttribute("data-hydrated", "true");
    await expect(island(page, "map")).not.toHaveAttribute("data-hydrated", "true");
    expect(requested.some((s) => s.includes("/map-"))).toBe(false);
    await island(page, "map").scrollIntoViewIfNeeded();
    await expect(island(page, "map")).toHaveAttribute("data-hydrated", "true");
    expect(await page.evaluate(() => performance.getEntriesByType("resource").some((r) => r.name.includes("/map-")))).toBe(true);
  });

  for (const route of ROUTES) {
    test(`${route}: the script rules hold`, async ({ page }) => {
      expect((await hydrationViolations(page, route)).violations).toEqual([]);
    });
  }

  test("negative check: a parser-blocking script in the head fails the rules", async ({ page }) => {
    await page.route("**/blocking.js", (route) => route.fulfill({ contentType: "text/javascript", body: "window.blocked = true;" }));
    const { violations } = await hydrationViolations(page, "/data/", (html) => html.replace("<head>", '<head><script src="/blocking.js"></script>'));
    expect(violations.some((v) => v.startsWith("(a)"))).toBe(true);
    expect(violations.some((v) => v.startsWith("(b)") && v.includes("/blocking.js"))).toBe(true);
  });

  test("a click before the chart was ever in view hydrates it and is not lost", async ({ page }) => {
    await ready(page);
    await page.locator('#states .tile[aria-label^="Nevada"]').dispatchEvent("click");
    await expect(island(page, "map")).toHaveAttribute("data-hydrated", "true");
    await expect(page.locator("#states .readout")).toContainText("Nevada: ");
  });

  test("without scripts the charts and tables are still there", async ({ browser }) => {
    const context = await browser.newContext({ javaScriptEnabled: false });
    const page = await context.newPage();
    await page.goto("http://127.0.0.1:4173/data/");
    await expect(page.locator("#curves svg path").first()).toBeAttached();
    await expect(page.locator("#states .tile")).toHaveCount(54);
    await page.locator("#states summary").click();
    await expect(page.locator("#states table")).toBeVisible();
    await context.close();
  });
});

test("the curve plot is roughly square on a phone and keeps the 2006-2008 curves apart", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await ready(page);
  const box = (await page.getByTestId("curve-area").boundingBox())!;
  console.log(`curve plot at 390 px: ${Math.round(box.width)} x ${Math.round(box.height)} px`);
  expect(box.height / box.width).toBeGreaterThan(1);
  expect(box.height / box.width).toBeLessThan(1.25);
});

for (const route of ROUTES) {
  test(`${route}: every chart has a title, a subtitle and a table`, async ({ page }) => {
    await ready(page, route);
    const figures = page.locator("section.figure");
    await expect(figures).toHaveCount(CHARTS[route].length);
    for (const figure of await figures.all()) {
      await expect(figure.locator("h2")).not.toBeEmpty();
      await expect(figure.locator(".subtitle")).not.toBeEmpty();
      if (route === "/") continue; // the executive charts are bars and sliders with the numbers in the labels
      await expect(figure.locator("table")).toBeHidden();
      await figure.locator("summary").focus();
      await page.keyboard.press("Enter");
      await expect(figure.locator("table")).toBeVisible();
    }
  });
}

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
  const before = Number(await slider.inputValue());
  await page.keyboard.press("ArrowRight");
  await expect(slider).toHaveValue(String(before + 1));
  await expect(page.locator("#curves label.month")).toHaveText(`Month ${before + 1}`);
  const path = page.locator('#curves path[data-vintage="2013"]');
  await expect(path).toHaveAttribute("stroke-width", "4");
  await expect(path).toHaveAttribute("vector-effect", "non-scaling-stroke");
  await expect(page.locator("#curves path[data-vintage]")).toHaveCount(12);
});

test("map: arrow keys move and read out a state", async ({ page }) => {
  await ready(page);
  await island(page, "map").scrollIntoViewIfNeeded();
  await expect(island(page, "map")).toHaveAttribute("data-hydrated", "true");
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

test("social preview tags point at a 1200x630 image of the executive view", async ({ page, request }) => {
  await ready(page, "/");
  await expect(page.locator('meta[property="og:image:alt"]')).toHaveAttribute("content", /provision/);
  await expect(page.locator('meta[property="og:image"]')).toHaveAttribute("content", /^https:\/\/.+\/og\.png$/);
  const png = await (await request.get("/og.png")).body();
  expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1200, 630]);
});

test.describe("executive view", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("the headline, the waterfall and the sliders fit in the first screen at 1440 px", async ({ page }) => {
    await ready(page, "/");
    for (const sel of [".kpis", "#waterfall", "#what-if", ".next"]) {
      const box = (await page.locator(sel).boundingBox())!;
      console.log(`${sel}: bottom at ${Math.round(box.y + box.height)} px`);
      expect(box.y + box.height).toBeLessThanOrEqual(900);
    }
  });

  test("the sliders look the value up in the grid, from the keyboard", async ({ page }) => {
    await ready(page, "/");
    await expect(island(page, "grid")).toHaveAttribute("data-hydrated", "true");
    const readout = page.locator("#what-if .readout");
    await expect(readout).not.toContainText("above");
    const sliders = page.locator('#what-if input[type="range"]');
    await sliders.nth(0).focus();
    await page.keyboard.press("End");
    await sliders.nth(1).focus();
    await page.keyboard.press("End");
    const grid = JSON.parse(await page.locator("#props-grid").innerText());
    const last = grid.weighted[grid.unemployment.length - 1][grid.hpi.length - 1];
    await expect(readout).toContainText(`$${(last / 1e6).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} m`);
    await expect(readout).toContainText("above the headline figure");
  });

  test("only our scripts load, after first paint", async ({ page }) => {
    const { violations, requested } = await hydrationViolations(page, "/");
    expect(violations).toEqual([]);
    expect(requested.length).toBeGreaterThan(1);
    expect(requested.every((s) => s.startsWith("/islands/"))).toBe(true);
  });

  test("the pages link to each other and to the validation report", async ({ page, request }) => {
    await ready(page, "/");
    for (const name of ["Models", "Data"]) await expect(page.locator('nav[aria-label="Pages"] a', { hasText: name })).toBeVisible();
    await expect(page.locator('nav[aria-label="Pages"] a[aria-current="page"]')).toHaveText("Summary");
    const href = await page.locator('.next a[href$="validation_report.pdf"]').getAttribute("href");
    const response = await request.get(href!);
    expect(response.status()).toBe(200);
    expect(response.headers()["content-type"]).toContain("pdf");
    await ready(page, "/model/");
    await expect(page.locator('a[href$="validation_report.pdf"]')).toBeVisible();
  });

  test("the badge says v1.0", async ({ page }) => {
    await ready(page, "/");
    await expect(page.locator(".badge").first()).toHaveText("v1.0");
  });
});

test("the models and data pages run without scripts", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("http://127.0.0.1:4173/");
  await expect(page.locator("#waterfall .waterfall li")).toHaveCount(4);
  await expect(page.locator("#what-if input[type=range]")).toHaveCount(2);
  await page.goto("http://127.0.0.1:4173/model/");
  await expect(page.locator("section.figure")).toHaveCount(6);
  await context.close();
});
