"use client";

import { useState } from "react";

type Props = { unemployment: number[]; hpi: number[]; weighted: number[][]; ead: number; centre: number };

const usd = (x: number) => `$${(x / 1e6).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} m`;

/** Two sliders over the precomputed grid: nothing is computed in the browser, the value is looked up. */
export default function Scenarios({ unemployment, hpi, weighted, ead, centre }: Props) {
  const [u, setU] = useState(0);
  const [h, setH] = useState(0);
  const value = weighted[u][h];
  const diff = value - centre;
  return (
    <div className="sliders">
      <label>
        <span>Unemployment shock: <b>+{unemployment[u]} points</b></span>
        <input type="range" min={0} max={unemployment.length - 1} step={1} value={u} onInput={(e) => setU(Number((e.target as HTMLInputElement).value))} aria-valuetext={`plus ${unemployment[u]} percentage points`} />
      </label>
      <label>
        <span>House price shock: <b>{hpi[h] === 0 ? "0%" : `${hpi[h]}%`}</b></span>
        <input type="range" min={0} max={hpi.length - 1} step={1} value={h} onInput={(e) => setH(Number((e.target as HTMLInputElement).value))} aria-valuetext={`${-hpi[h]} percent fall`} />
      </label>
      <p className="readout" aria-live="polite">
        Weighted ECL <strong>{usd(value)}</strong>, coverage <strong>{((100 * value) / ead).toFixed(2)}%</strong>
        <br />
        {diff === 0 ? "the headline figure" : `${usd(diff)} above the headline figure`}
      </p>
    </div>
  );
}
