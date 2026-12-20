"use client";

import { useState, type PointerEvent } from "react";
import type { Series } from "@/lib/data";
import { pointAt } from "@/lib/point";

type Props = {
  alt: string;
  series: Series[];
  maxMonth: number;
  maxRate: number;
  horizon: number;
  xTicks: number[];
  yTicks: number[];
  colors: string[];
  faded: string;
};

const DASHES = ["none", "10 6", "12 5 2 5"];

export default function Curves({ alt, series, maxMonth, maxRate, horizon, xTicks, yTicks, colors, faded }: Props) {
  const [isolated, setIsolated] = useState<number | null>(null);
  const [hover, setHover] = useState<number | null>(null);
  const [month, setMonth] = useState(horizon);
  const active = hover ?? isolated;
  const ordered = [...series].sort((a, b) => Number(a.vintage === active) - Number(b.vintage === active) || Number(a.highlight >= 0) - Number(b.highlight >= 0));
  const chosen = series.find((s) => s.vintage === active);
  const point = chosen ? pointAt(chosen.points, month) : null;
  const colour = (s: Series) => (s.highlight >= 0 ? colors[s.highlight] : faded);

  function pick(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const at = Math.round(Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)) * maxMonth);
    const y = (1 - (event.clientY - box.top) / box.height) * maxRate;
    setMonth(at);
    if (isolated !== null) return;
    let best: number | null = null;
    let gap = Infinity;
    for (const s of series) {
      const p = pointAt(s.points, at);
      if (!p || at > s.points[s.points.length - 1][0]) continue;
      if (Math.abs(p[1] - y) < gap) [best, gap] = [s.vintage, Math.abs(p[1] - y)];
    }
    setHover(best);
  }

  return (
    <div>
      <p className="readout" aria-live="polite">
        {chosen && point ? (
          <>
            <strong>{chosen.vintage}</strong>: {point[1].toFixed(2)}% of loans had defaulted by month {point[0]}
          </>
        ) : (
          "Point at or tap a line, or choose a vintage below."
        )}
      </p>
      <div className="plot">
        <div className="y-axis" aria-hidden="true">
          {yTicks.map((t) => (
            <span key={t} style={{ bottom: `${(100 * t) / maxRate}%` }}>{t}%</span>
          ))}
        </div>
        <div className="plot-area" data-testid="curve-area" onPointerMove={pick} onPointerDown={pick} onPointerLeave={(e) => e.pointerType === "mouse" && setHover(null)}>
          <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" role="img" aria-label={alt}>
            {yTicks.map((t) => (
              <line key={t} x1="0" x2="1000" y1={1000 - (1000 * t) / maxRate} y2={1000 - (1000 * t) / maxRate} className="grid-line" />
            ))}
            {ordered.map((s) => (
              <path
                key={s.vintage}
                data-vintage={s.vintage}
                d={s.path}
                fill="none"
                vectorEffect="non-scaling-stroke"
                stroke={s.vintage === active && s.highlight < 0 ? "var(--text)" : colour(s)}
                strokeWidth={s.vintage === active ? 4 : s.highlight >= 0 ? 2.5 : 1}
                strokeDasharray={s.highlight >= 0 ? DASHES[s.highlight] : "none"}
                opacity={active === null || s.vintage === active ? 1 : 0.25}
              />
            ))}
            {point && <line className="cursor" x1={(1000 * point[0]) / maxMonth} x2={(1000 * point[0]) / maxMonth} y1="0" y2="1000" />}
          </svg>
          {series.filter((s) => s.highlight >= 0 && s.points.length).map((s) => {
            const [m, y] = s.points[s.points.length - 1];
            return (
              <span
                key={s.vintage}
                className="end-label"
                aria-hidden="true"
                style={{ left: `${(100 * m) / maxMonth}%`, bottom: `${(100 * y) / maxRate}%`, color: colour(s), opacity: active === null || s.vintage === active ? 1 : 0.25 }}
              >
                {s.vintage}
              </span>
            );
          })}
          {point && chosen && <span className="dot" style={{ left: `${(100 * point[0]) / maxMonth}%`, bottom: `${(100 * point[1]) / maxRate}%` }} />}
        </div>
      </div>
      <div className="x-axis" aria-hidden="true">
        {xTicks.map((t) => (
          <span key={t} style={{ left: `${(100 * t) / maxMonth}%` }}>{t}</span>
        ))}
      </div>
      <p className="axis-title">Months since first payment</p>
      <label className="month">
        Month {month}
        <input type="range" min={0} max={maxMonth} value={month} onChange={(e) => setMonth(Number(e.target.value))} />
      </label>
      <div className="legend" role="group" aria-label="Show one vintage">
        {series.map((s) => (
          <button
            key={s.vintage}
            type="button"
            aria-pressed={isolated === s.vintage}
            onClick={() => {
              setHover(null);
              setIsolated(isolated === s.vintage ? null : s.vintage);
            }}
          >
            <svg width="22" height="6" aria-hidden="true">
              <line x1="0" x2="22" y1="3" y2="3" stroke={colour(s)} strokeWidth={s.highlight >= 0 ? 3 : 1.5} strokeDasharray={s.highlight >= 0 ? DASHES[s.highlight] : "none"} />
            </svg>
            {s.vintage}
          </button>
        ))}
      </div>
    </div>
  );
}
