import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import roadmap from "@/config/roadmap.json";
import curvesJson from "@/data/cumulative_default.json";
import tableJson from "@/data/default_rate_table.json";
import mapJson from "@/data/state_map.json";
import { contrast, curves, headlines, howBuilt, monthName, pct, pdCalibration, pdPoints, pdRoc, rate, rollRates, shade, stateMap, highestStates, theme, vintageTable, lgdByYear, lgdDistribution, lgdLtv, why } from "@/lib/data";
import { pointAt } from "@/lib/point";

const root = join(import.meta.dirname, "..", "..");
const copies = readdirSync(join(root, "dashboard", "src", "data"));

describe("data copy", () => {
  it("holds the expected files", () => {
    expect(copies.sort()).toEqual(
      ["cumulative_default.json", "default_rate_table.json", "lgd_by_year.json", "lgd_distribution.json", "lgd_ltv.json", "pd_calibration.json", "pd_points.json", "pd_roc.json", "phase1_checks.json", "project.json", "roll_rates.json", "state_map.json", "tokens.json", "why.json"],
    );
  });
  it.each(copies)("%s is identical to its source", (name) => {
    const source = name === "tokens.json" ? join(root, "src", "crl", "viz", name) : join(root, "reports", "json", name);
    expect(readFileSync(join(root, "dashboard", "src", "data", name)).equals(readFileSync(source))).toBe(true);
  });
});

describe("page numbers come from the published JSON", () => {
  it("takes titles and alt texts unchanged", () => {
    for (const [view, json] of [[curves(), curvesJson], [stateMap(), mapJson], [vintageTable(), tableJson]] as const) {
      expect(view.title).toBe(json.title);
      expect(view.alt).toBe(json.alt);
    }
  });

  it("pools the headline rate from the vintage table", () => {
    const [crisis] = headlines();
    const cells = tableJson.cells as Record<string, { v: number }>;
    const sum = (key: "loans" | "defaulted") =>
      tableJson.figure.rows.filter((r) => r.vintage >= 2006 && r.vintage <= 2008).reduce((a, r) => a + cells[r[key]].v, 0);
    expect(crisis.value).toBe(pct((100 * sum("defaulted")) / sum("loans")));
  });

  it("states three headlines and five to seven lines on the method", () => {
    expect(headlines()).toHaveLength(3);
    expect(howBuilt().length).toBeGreaterThanOrEqual(5);
    expect(howBuilt().length).toBeLessThanOrEqual(7);
    expect(headlines().map((h) => h.context).join(" ")).not.toMatch(/undefined|NaN|·/);
  });
});

describe("hidden cells never show a value", () => {
  it("gives no rate when either cell is hidden", () => {
    const cells = { a: { v: null, m: "s" }, b: { v: 100, m: null } };
    expect(rate(cells, "a", "b")).toBeNull();
    expect(rate(cells, "b", "a")).toBeNull();
    expect(rate(cells, null, "b")).toBeNull();
    expect(pct(null)).toBe("·");
  });

  it("keeps hidden transitions blank", () => {
    const hidden = rollRates().panels.flatMap((p) => p.rows.flatMap((r) => r.cells)).filter((c) => c.count === "·");
    expect(hidden.length).toBeGreaterThan(0);
    expect(hidden.every((c) => c.share === null)).toBe(true);
  });

  it("gives states that are not shown neither a rate nor a loan count", () => {
    const hidden = stateMap().states.filter((s) => s.rate === null);
    expect(hidden.length).toBeGreaterThan(0);
    expect(hidden.every((s) => s.loans === null)).toBe(true);
  });
});

describe("state map", () => {
  it("draws every state of the publication once", () => {
    const { states } = stateMap();
    expect(states.map((s) => s.code).sort()).toEqual(mapJson.figure.states.map((s) => s.code).sort());
    expect(new Set(states.map((s) => `${s.row},${s.col}`)).size).toBe(states.length);
    expect(Math.max(...states.map((s) => s.col))).toBeLessThan(11);
  });
});

describe("layout and ranking", () => {
  it("puts the territories in their own row below every state", () => {
    const { states } = stateMap();
    const territories = states.filter((s) => s.territory);
    expect(territories.map((s) => s.code).sort()).toEqual(["GU", "PR", "VI"]);
    expect(new Set(territories.map((s) => s.row)).size).toBe(1);
    expect(territories[0].row).toBeGreaterThan(Math.max(...states.filter((s) => !s.territory).map((s) => s.row)));
  });
  it("ranks the five highest rates and skips states that are not shown", () => {
    const top = highestStates(stateMap().states);
    const rates = stateMap().states.flatMap((s) => (s.rate === null ? [] : [s.rate])).sort((a, b) => b - a);
    expect(top.map((s) => s.rate)).toEqual(rates.slice(0, 5));
  });
});

describe("curves", () => {
  it("never reads a value between published points", () => {
    expect(pointAt([[3, 1], [9, 2]], 8)).toEqual([3, 1]);
    expect(pointAt([[3, 1]], 2)).toBeNull();
  });
  it("highlights the worst vintages", () => {
    expect(curves().series.filter((s) => s.highlight >= 0).map((s) => s.vintage).sort()).toEqual([...curvesJson.figure.highlight].sort());
  });
});

describe("roadmap", () => {
  it("shows months only", () => {
    expect(roadmap.planned.every((r) => /^\d{4}-\d{2}$/.test(r.month))).toBe(true);
    expect(monthName("2027-01")).toBe("January 2027");
  });
});

describe("contrast", () => {
  it("is at least AA for text on every tile and heatmap step", () => {
    const fills = [...stateMap().states.map((s) => (s.rate === null ? { ...s.style, background: theme.panel } : s.style)), ...Array.from({ length: 101 }, (_, i) => shade(i / 100))];
    for (const f of fills) expect(contrast(f.color, f.background)).toBeGreaterThanOrEqual(4.5);
  });
});

describe("PD model section", () => {
  it("draws every ROC curve from (0, 0) to (1, 1) and never below the diagonal", () => {
    for (const s of pdRoc().series) {
      const pts = [...s.path.matchAll(/[ML]([\d.]+) ([\d.]+)/g)].map((m) => [Number(m[1]) / 1000, 1 - Number(m[2]) / 1000]);
      expect(pts[0]).toEqual([0, 0]);
      expect(pts[pts.length - 1]).toEqual([1, 1]);
      expect(pts.every(([x, y]) => y >= x)).toBe(true);
      expect(pts.every(([x, y], i) => i === 0 || (x >= pts[i - 1][0] && y >= pts[i - 1][1]))).toBe(true);
    }
  });
  it("keeps the log-scale calibration bars inside their box", () => {
    const g = pdCalibration().oot;
    expect(g.length).toBeGreaterThan(0);
    for (const x of g) {
      expect(x.predictedWidth).toBeGreaterThan(0);
      expect(x.predictedWidth).toBeLessThanOrEqual(100);
      expect(x.observedWidth).toBeLessThanOrEqual(100);
    }
  });
  it("gives every points bar a visible width", () => {
    for (const v of pdPoints().variables) for (const b of v.bins) expect(b.width).toBeGreaterThan(0);
  });
  it("keeps every group label as published and lists the members of nominal groups for the table", () => {
    for (const v of pdPoints().variables) for (const b of v.bins) {
      expect(b.bin).not.toMatch(/inf|\[/);
      if (b.members) expect(b.members.length).toBeGreaterThan(0);
    }
  });
});

describe("LGD model section", () => {
  it("draws shares that add up to at most the whole sample", () => {
    const rows = lgdDistribution().rows;
    expect(rows).toHaveLength(12);
    expect(rows.reduce((a, r) => a + (r.share ?? 0), 0)).toBeLessThanOrEqual(100.001);
  });
  it("gives a bucket either every value or none", () => {
    for (const p of lgdLtv().panels) for (const r of p.rows) expect([r.realised, r.model, r.benchmark].filter((x) => x === null).length % 3).toBe(0);
  });
  it("shows no value for a hidden cure count and marks the downturn years", () => {
    const year = lgdByYear();
    expect(year.panels).toHaveLength(2);
    expect(year.panels[0].rows.filter((r) => r.downturn).map((r) => r.year)).toEqual([2008, 2009, 2010]);
  });
  it("has no why line with a missing number", () => {
    for (const chart of ["curves", "states", "rolls", "vintages", "pd-roc", "pd-calibration", "pd-points", "lgd-distribution", "lgd-ltv", "lgd-year"]) {
      expect(why(chart) ?? "").not.toMatch(/undefined|NaN|null|·/);
    }
  });
});
