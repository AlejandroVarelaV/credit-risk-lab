"use client";

import { useRef, useState, type KeyboardEvent } from "react";
import type { State } from "@/lib/data";

type Props = { alt: string; states: State[]; horizon: number; min: number };

/** States arrive sorted by row, then column. Arrow keys walk the grid; only one tile is a tab stop. */
export default function TileMap({ alt, states, horizon, min }: Props) {
  const [selected, setSelected] = useState<string | null>(null);
  const [focus, setFocus] = useState(0);
  const tiles = useRef<(HTMLButtonElement | null)[]>([]);
  const chosen = states.find((s) => s.code === selected);
  const text = (s: State) =>
    s.rate === null
      ? `${s.name}: not shown (fewer than ${min} loans or ${min} defaults, or pooled to protect such a count)`
      : `${s.name}: ${s.rate.toFixed(1)}% of ${s.loans!.toLocaleString("en-US")} loans defaulted within ${horizon} months`;

  function move(event: KeyboardEvent, i: number) {
    const here = states[i];
    let next: number | undefined;
    if (event.key === "ArrowRight") next = Math.min(states.length - 1, i + 1);
    else if (event.key === "ArrowLeft") next = Math.max(0, i - 1);
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = states.length - 1;
    else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      const step = event.key === "ArrowDown" ? 1 : -1;
      const rows = states.filter((s) => (s.row - here.row) * step > 0).map((s) => s.row);
      if (rows.length) {
        const row = step > 0 ? Math.min(...rows) : Math.max(...rows);
        const near = states.filter((s) => s.row === row).sort((a, b) => Math.abs(a.col - here.col) - Math.abs(b.col - here.col))[0];
        next = states.indexOf(near);
      }
    } else return;
    event.preventDefault();
    if (next === undefined) return;
    setFocus(next);
    tiles.current[next]?.focus();
  }

  return (
    <div>
      <p className="readout" aria-live="polite">{chosen ? text(chosen) : "Point at, tap or use the arrow keys on a state."}</p>
      <div className="tiles" role="group" aria-label={alt}>
        {states.map((s, i) => (
          <button
            key={s.code}
            ref={(el) => {
              tiles.current[i] = el;
            }}
            type="button"
            className={["tile", s.rate === null && "nodata", s.territory && "territory"].filter(Boolean).join(" ")}
            style={{ gridRow: s.row + 1, gridColumn: s.col + 1, ...s.style }}
            tabIndex={i === focus ? 0 : -1}
            aria-label={text(s)}
            aria-pressed={selected === s.code}
            onClick={() => setSelected(s.code)}
            onPointerEnter={(e) => e.pointerType === "mouse" && setSelected(s.code)}
            onFocus={() => {
              setFocus(i);
              setSelected(s.code);
            }}
            onKeyDown={(e) => move(e, i)}
          >
            <b>{s.code}</b>
            <span>{s.rate === null ? "·" : `${s.rate.toFixed(1)}%`}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
