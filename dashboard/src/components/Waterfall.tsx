import { usd } from "@/lib/data";
import type { eclWaterfall } from "@/lib/data";

/** Baseline, the weighted uplift of each scenario over it, and the weighted total: drawn as bars on one scale. */
export default function Waterfall({ steps, alt }: { steps: ReturnType<typeof eclWaterfall>["steps"]; alt: string }) {
  return (
    <ul className="waterfall" aria-label={alt}>
      {steps.map((s) => (
        <li key={s.label} className={s.kind}>
          <span>{s.label}</span>
          <span className="track" aria-hidden="true"><i style={{ left: `${s.left}%`, width: `${s.width}%` }} /></span>
          <span>{s.kind === "delta" ? "+" : ""}{usd(s.value)}</span>
        </li>
      ))}
    </ul>
  );
}
