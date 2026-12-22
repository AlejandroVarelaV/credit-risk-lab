// Every number, title and alt text of the page comes from the published JSON imported here, at build time.
import { scaleLinear } from "d3-scale";
import { line } from "d3-shape";
import curvesJson from "@/data/cumulative_default.json";
import tableJson from "@/data/default_rate_table.json";
import pdCalibrationJson from "@/data/pd_calibration.json";
import pdPointsJson from "@/data/pd_points.json";
import pdRocJson from "@/data/pd_roc.json";
import checksJson from "@/data/phase1_checks.json";
import projectJson from "@/data/project.json";
import rollJson from "@/data/roll_rates.json";
import mapJson from "@/data/state_map.json";
import lgdYearJson from "@/data/lgd_by_year.json";
import lgdDistributionJson from "@/data/lgd_distribution.json";
import lgdLtvJson from "@/data/lgd_ltv.json";
import whyJson from "@/data/why.json";
import eclGridJson from "@/data/ecl_grid.json";
import eclPortfolioJson from "@/data/ecl_portfolio.json";
import eclResultsJson from "@/data/ecl_results.json";
import eclWaterfallJson from "@/data/ecl_waterfall.json";
import eclWhyJson from "@/data/ecl_why.json";
import tokens from "@/data/tokens.json";

export type Cell = { v: number | null; m: string | null };
type Cells = Record<string, Cell>;

export const theme = tokens.themes.dark;
export const project = projectJson;
export const definitions = checksJson.stats.definitions;
export const reference = checksJson.stats.reference;
export const MARK = "·";

export const int = (x: number) => x.toLocaleString("en-US");
export const pct = (x: number | null, digits = 1) => (x === null ? MARK : x > 0 && x < 0.05 && digits === 1 ? "<0.1%" : `${x.toFixed(digits)}%`);
export const count = (cell: Cell) => (cell.v === null ? MARK : int(cell.v));

/** A share in percent, or null when either count is hidden. */
export function rate(cells: Cells, num: string | null, den: string | null): number | null {
  if (!num || !den) return null;
  const n = cells[num]?.v ?? null;
  const d = cells[den]?.v ?? null;
  return n === null || !d ? null : (100 * n) / d;
}

const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};
const mix = (a: string, b: string, t: number) =>
  "#" + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t).toString(16).padStart(2, "0")).join("");

/** Fill of the sequential scale (panel to accent) and the text colour with the highest contrast on it. */
export function shade(t: number): { background: string; color: string } {
  return textOn(mix(theme.panel, theme.accent, Math.min(1, Math.max(0, t))));
}
export function textOn(background: string): { background: string; color: string } {
  const color = [theme.text, theme.background, "#000000", "#ffffff"].reduce((best, c) => (contrast(c, background) > contrast(best, background) ? c : best));
  return { background, color };
}

// ---------------------------------------------------------------- cumulative default curves
export type Series = { vintage: number; highlight: number; path: string; points: [number, number][] };

export function curves() {
  const { figure, title, alt, subtitle, note } = curvesJson;
  const cells = curvesJson.cells as Cells;
  const raw = figure.series.map((s) => ({
    vintage: s.vintage,
    highlight: [...figure.highlight].sort().indexOf(s.vintage),
    points: (s.points as [number, string][]).flatMap(([m, cid]) => {
      const y = rate(cells, cid, s.loans);
      return y === null ? [] : ([[m, Number(y.toFixed(3))]] as [number, number][]);
    }),
  }));
  const maxMonth = Math.max(...raw.flatMap((s) => s.points.map((p) => p[0])));
  // just above the highest point, so the curves use the height
  const y = scaleLinear().domain([0, 1.04 * Math.max(...raw.flatMap((s) => s.points.map((p) => p[1])))]);
  const maxRate = y.domain()[1];
  // paths live in a 1000 x 1000 box that is stretched to the plot; labels are HTML, placed by percentage
  const x = scaleLinear().domain([0, maxMonth]).range([0, 1000]);
  y.range([1000, 0]);
  const path = line<[number, number]>().x((p) => Number(x(p[0]).toFixed(1))).y((p) => Number(y(p[1]).toFixed(1)));
  const series: Series[] = raw.map((s) => ({ ...s, path: path(s.points) ?? "" }));
  return {
    title, alt, subtitle, note, series, maxMonth, maxRate,
    horizon: tableJson.figure.horizon,
    yTicks: y.ticks(5),
    xTicks: scaleLinear().domain([0, maxMonth]).ticks(5),
  };
}

// ---------------------------------------------------------------- state tile map
export function stateMap() {
  const { figure, title, alt, subtitle, note } = mapJson;
  const cells = mapJson.cells as Cells;
  const min = definitions.min_cell;
  const states = figure.states.map((s) => {
    const loans = s.loans ? (cells[s.loans]?.v ?? null) : null;
    const defaulted = s.defaulted ? (cells[s.defaulted]?.v ?? null) : null;
    const shown = loans !== null && defaulted !== null && loans >= min && defaulted >= min;
    return { code: s.code, name: s.name, row: s.row, col: s.col, territory: "territory" in s, loans: shown ? loans : null, rate: shown ? (100 * defaulted) / loans : null };
  });
  const highest = Math.max(...states.map((s) => s.rate ?? 0));
  return {
    title, alt, subtitle, note, highest,
    national: rate(cells, figure.national.defaulted, figure.national.loans),
    horizon: figure.horizon,
    vintages: figure.vintages as [number, number],
    states: states
      .map((s) => ({ ...s, style: s.rate === null ? { background: "transparent", color: theme.text } : shade(s.rate / highest) }))
      .sort((a, b) => a.row - b.row || a.col - b.col),
  };
}
export type State = ReturnType<typeof stateMap>["states"][number];

export function highestStates(states: State[], n = 5) {
  return states.flatMap((s) => (s.rate === null ? [] : [{ code: s.code, name: s.name, rate: s.rate }])).sort((a, b) => b.rate - a.rate || a.name.localeCompare(b.name)).slice(0, n);
}

// ---------------------------------------------------------------- roll rates
export const STATE_SHORT: Record<string, string> = { current: "current", "30": "30 d", "60": "60 d", "90+": "90+ d", prepaid: "paid", liquidated: "liq." };
export const STATE_LABEL: Record<string, string> = { current: "current", "30": "30 days", "60": "60 days", "90+": "90+ days", prepaid: "prepaid", liquidated: "liquidated" };

export function rollRates() {
  const { figure, title, alt, subtitle, note } = rollJson;
  const cells = rollJson.cells as Cells;
  return {
    title, alt, subtitle, note,
    to: figure.to,
    panels: figure.panels.map((p) => ({
      period: p.period,
      rows: p.rows.map((r) => ({
        from: r.from,
        total: count(cells[r.total]),
        cells: r.cells.map((cid) => ({ share: rate(cells, cid, r.total), count: count(cells[cid]) })),
      })),
    })),
  };
}

// ---------------------------------------------------------------- vintage table
export function vintageTable() {
  const { figure, title, alt, subtitle, note } = tableJson;
  const cells = tableJson.cells as Cells;
  const rows = figure.rows.map((r) => ({
    vintage: r.vintage,
    restricted: r.restricted,
    worst: figure.worst.includes(r.vintage),
    loans: count(cells[r.loans]),
    defaulted: count(cells[r.defaulted]),
    rate: rate(cells, r.defaulted, r.loans),
  }));
  return { title, alt, subtitle, note, rows, highest: Math.max(...rows.map((r) => r.rate ?? 0)) };
}

/** Default rate of a range of vintages, pooled from the vintage table. */
export function pooledRate(first: number, last: number): number | null {
  const cells = tableJson.cells as Cells;
  const rows = tableJson.figure.rows.filter((r) => r.vintage >= first && r.vintage <= last);
  let loans = 0;
  let defaulted = 0;
  for (const r of rows) {
    const n = cells[r.loans].v;
    const k = cells[r.defaulted].v;
    if (n === null || k === null) return null;
    loans += n;
    defaulted += k;
  }
  return loans ? (100 * defaulted) / loans : null;
}

export function headlines() {
  const [from, to] = mapJson.figure.vintages;
  const laterFrom = to + 1;
  const laterTo = definitions.last_vintage;
  const horizon = tableJson.figure.horizon;
  return [
    {
      value: pct(pooledRate(from, to)),
      context: `of ${from}-${to} loans defaulted within ${horizon} months, against ${pct(pooledRate(laterFrom, laterTo))} for ${laterFrom}-${laterTo}.`,
    },
    {
      value: int(project.loans),
      context: `mortgages and ${int(project.loan_months)} loan-months analysed, vintages ${definitions.first_vintage}-${definitions.last_vintage}.`,
    },
    {
      value: int(reference.episodes),
      context: `default episodes checked against an independent implementation, ${int(reference.mismatches)} mismatches.`,
    },
  ];
}

export function howBuilt(): string[] {
  const d = definitions;
  return [
    `Data: Freddie Mac loan-level sample files, vintages ${d.first_vintage}-${d.last_vintage}, with unemployment and house price series from FRED.`,
    `Default: ${d.default_days} days or more past due, repossession, or the loan ending at a loss. A loan is cured after ${d.cure_months} months on time (${d.cure_months_modified} if its terms were changed).`,
    `Two tables: one to model the chance of default over the next ${d.pd_horizon_months} months, one to model the loss when it happens.`,
    "No peeking at the future: tests delete later data, rebuild, and require every input to stay the same.",
    "Second opinion: default episodes are recomputed by separate code and compared one by one.",
    `Privacy: a count covering fewer than ${d.min_cell} loans is never published, nor can it be worked out from totals.`,
  ];
}

export function monthName(ym: string): string {
  const [year, month] = ym.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, 1)).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
}

// ---------------------------------------------------------------- PD model (Phase 2)
const MODEL_NAME: Record<string, string> = { scorecard: "Scorecard", xgb: "XGBoost" };
const SAMPLE_NAME: Record<string, string> = { in_time: "in time", oot_all: "out of time" };

/** ROC curves: cumulative share of defaults caught against cumulative share of non-defaults, from the highest score down, at the published score bins. */
export function pdRoc() {
  const { figure, title, alt, subtitle, note } = pdRocJson;
  const cells = pdRocJson.cells as Cells;
  const series = figure.series.map((s) => {
    const D = cells[s.total_d].v ?? 0;
    const N = cells[s.total_n].v ?? 0;
    let d = 0;
    let n = 0;
    const points: [number, number][] = [[0, 0]];
    for (const [cd, cn] of s.bins as [string, string][]) {
      d += cells[cd].v ?? 0;
      n += cells[cn].v ?? 0;
      points.push([n / N, d / D]);
    }
    const path = points.map(([x, y], i) => `${i ? "L" : "M"}${(1000 * x).toFixed(1)} ${(1000 * (1 - y)).toFixed(1)}`).join(" ");
    return {
      key: `${s.model}-${s.sample}`, model: s.model, sample: s.sample, label: `${MODEL_NAME[s.model]}, ${SAMPLE_NAME[s.sample]}`,
      auc: s.auc, gini: s.gini, path, points: points.length - 1,
      colour: theme.series[s.model === "scorecard" ? 0 : 1], dash: s.sample === "in_time" ? "10 6" : "none",
    };
  });
  return { title, alt, subtitle, note, series, ticks: [0, 25, 50, 75, 100] };
}

/** Predicted PD and observed default rate per grade, out of time and in development. */
export function pdCalibration() {
  const { figure, title, alt, subtitle, note } = pdCalibrationJson;
  const cells = pdCalibrationJson.cells as Cells;
  const grades = (sample: string) =>
    (figure.series.find((s) => s.sample === sample)?.grades ?? []).map((g) => ({
      grade: g.grade, rows: count(cells[g.rows]), defaults: count(cells[g.defaults]), predicted: 100 * g.predicted, observed: rate(cells, g.defaults, g.rows),
    }));
  const oot = grades("oot_all");
  const all = oot.flatMap((g) => [g.predicted, g.observed ?? g.predicted]).filter((x) => x > 0);
  const lo = Math.log10(Math.min(...all)) - 0.1;
  const hi = Math.log10(Math.max(...all)) + 0.05;
  const width = (x: number | null) => (x === null || x <= 0 ? 0 : (100 * (Math.log10(x) - lo)) / (hi - lo));
  // the page draws the point estimates only (the 95% intervals are in the table of the repository figure)
  return { title, alt, subtitle: subtitle.replace(", with 95% Jeffreys intervals", ", out of time, log scale"), note, oot: oot.map((g) => ({ ...g, predictedWidth: width(g.predicted), observedWidth: width(g.observed) })) };
}

/** Scorecard points by group for the variables with the widest range. */
export function pdPoints() {
  const { figure, title, alt, subtitle, note } = pdPointsJson;
  const cells = pdPointsJson.cells as Cells;
  const all = figure.variables.flatMap((v) => v.bins.map((b) => b.points));
  const top = Math.max(...all);
  const lo = Math.min(...all) - 0.08 * (top - Math.min(...all)); // the lowest bar stays visible
  const hi = top;
  return {
    title, alt, subtitle, note, lo, hi,
    variables: figure.variables.map((v) => ({
      variable: v.variable, label: v.label, range: v.range,
      bins: v.bins.map((b) => ({ bin: b.bin, members: (b as { members?: string[] | null }).members ?? null, points: b.points, width: (100 * (b.points - lo)) / (hi - lo), rows: count(cells[b.rows]), defaults: count(cells[b.defaults]) })),
    })),
  };
}

/** The "why" line of a chart; absent when the published numbers did not support one. */
export function why(chart: string): string | undefined {
  return (whyJson.figure.lines as Record<string, { text: string }>)[chart]?.text;
}

const HIST_LABELS = ["no loss", ...Array.from({ length: 10 }, (_, i) => `${10 * i}-${10 * i + 10}%`), "over 100%"];

/** Phase 3: how loss given default is spread. */
export function lgdDistribution() {
  const { figure, title, alt, subtitle, note } = lgdDistributionJson;
  const cells = lgdDistributionJson.cells as Cells;
  const rows = figure.bins.map((id, i) => ({ label: HIST_LABELS[i], count: count(cells[id]), share: rate(cells, id, figure.total) }));
  const top = Math.max(...rows.map((r) => r.share ?? 0), 1);
  return { title, alt, subtitle, note, rows: rows.map((r) => ({ ...r, width: (100 * (r.share ?? 0)) / top })) };
}

type Bucket = { realised: number; realised_ci: number[]; model: number; model_ci: number[]; benchmark: number } | null;

/** Phase 3: realised against predicted loss by updated LTV, in shares of the balance turned into percent. */
export function lgdLtv() {
  const { figure, title, alt, subtitle, note } = lgdLtvJson;
  const panels = figure.panels as { label: string; rows: Bucket[] }[];
  const top = Math.max(...panels.flatMap((p) => p.rows.flatMap((r) => (r ? [r.realised, r.model, r.benchmark] : []))), 0.01);
  const part = (x: number | undefined) => (x === undefined ? null : 100 * x);
  const width = (x: number | undefined) => (x === undefined ? 0 : (100 * x) / top);
  return {
    title, alt, subtitle, note,
    panels: panels.map((p) => ({
      label: p.label,
      rows: p.rows.map((r, i) => ({
        bucket: figure.labels[i], realised: part(r?.realised), model: part(r?.model), benchmark: part(r?.benchmark),
        realisedWidth: width(r?.realised), modelWidth: width(r?.model),
      })),
    })),
  };
}

/** Phase 3: loss and cure share by the year the default started. */
export function lgdByYear() {
  const { figure, title, alt, subtitle, note } = lgdYearJson;
  const cells = lgdYearJson.cells as Cells;
  const rows = figure.rows as { year: number; realised: number | null; model: number | null; cured: string; all: string }[];
  const share = (x: number | null) => (x === null ? null : 100 * x);
  const series = [
    { key: "realised", label: "Mean loss per default", values: rows.map((r) => share(r.realised)) },
    { key: "cured", label: "Share of default episodes that cured", values: rows.map((r) => rate(cells, r.cured, r.all)) },
  ];
  return {
    title, alt, subtitle, note,
    panels: series.map((s) => {
      const top = Math.max(...s.values.map((v) => v ?? 0), 1);
      return { ...s, rows: rows.map((r, i) => ({ year: r.year, value: s.values[i], width: (100 * (s.values[i] ?? 0)) / top, downturn: figure.downturn_years.includes(r.year) })) };
    }),
    table: rows.map((r, i) => ({ year: r.year, realised: series[0].values[i], model: share(r.model), cured: series[1].values[i] })),
  };
}

// ---------------------------------------------------------------- Phase 4: IFRS 9 ECL (executive view)
export const usd = (x: number, digits = 1) => `$${(x / 1e6).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })} m`;
const ECL_SCENARIOS = ["baseline", "adverse", "severely_adverse"] as const;
const SCENARIO_NAME: Record<string, string> = { baseline: "Baseline", adverse: "Adverse", severely_adverse: "Severely adverse" };

/** The "why" line of an ECL chart. */
export function eclWhy(chart: string): string | undefined {
  return (eclWhyJson.figure.lines as Record<string, { text: string }>)[chart]?.text;
}

export function eclHeadline() {
  const r = eclResultsJson.figure;
  const cells = eclPortfolioJson.cells as Cells;
  const ead = r.ead as Record<string, number>;
  const weighted = r.weighted as Record<string, number>;
  const stages = [1, 2, 3].map((s) => ({
    stage: s, loans: cells[`st.2018.${s}.n`].v, ead: ead[`stage${s}`], share: (100 * ead[`stage${s}`]) / r.ead_total, ecl: weighted[`stage${s}`],
  }));
  const weights = r.weights as Record<string, number>;
  const scenarios = r.scenarios as Record<string, { ecl: { total: number } }>;
  return {
    weighted: r.weighted.total, coverage: 100 * r.weighted_coverage, ead: r.ead_total, reportDate: r.report_date, stages,
    scenarios: ECL_SCENARIOS.map((k) => ({ key: k, name: SCENARIO_NAME[k], weight: 100 * weights[k], ecl: scenarios[k].ecl.total })),
  };
}

export function eclWaterfall() {
  const { figure, title, alt, subtitle, note } = eclWaterfallJson;
  const top = Math.max(...figure.steps.map((s) => (s.kind === "total" ? s.value : 0)));
  let run = 0;
  const steps = figure.steps.map((s) => {
    const from = s.kind === "total" ? 0 : run;
    run = s.kind === "total" ? s.value : run + s.value;
    return { label: s.label, kind: s.kind, value: s.value, left: (100 * from) / top, width: (100 * s.value) / top, end: run };
  });
  return { title, alt, subtitle, note, steps };
}

/** The grid of weighted ECL by unemployment and house price shock, for the sliders. */
export function eclGrid() {
  const { figure, title, alt, subtitle, note } = eclGridJson;
  return {
    title, alt, subtitle, note,
    unemployment: figure.unemployment_pp as number[], hpi: figure.hpi_pct as number[], weighted: figure.weighted as number[][], ead: figure.ead as number, centre: figure.centre as number,
  };
}
