import Figure from "@/components/Figure";
import { MARK, pct, pdCalibration, pdPoints, pdRoc, why } from "@/lib/data";

/** Phase 2: three static charts (no script needed), each with its table. */
export default function PdModel() {
  const roc = pdRoc();
  const cal = pdCalibration();
  const pts = pdPoints();
  return (
    <>
      <Figure
        id="pd-roc"
        title={roc.title}
        subtitle={roc.subtitle}
        note={roc.note}
        why={why("pd-roc")}
        table={
          <table>
            <thead>
              <tr><th scope="col">Model, sample</th><th scope="col">AUC</th><th scope="col">Gini</th></tr>
            </thead>
            <tbody>
              {roc.series.map((s) => (
                <tr key={s.key}><th scope="row">{s.label}</th><td>{s.auc.toFixed(3)}</td><td>{s.gini.toFixed(3)}</td></tr>
              ))}
            </tbody>
          </table>
        }
      >
        <div className="roc">
        <div className="plot">
          <div className="y-axis" aria-hidden="true">
            {roc.ticks.map((t) => <span key={t} style={{ bottom: `${t}%` }}>{t}%</span>)}
          </div>
          <div className="plot-area square">
            <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" role="img" aria-label={roc.alt}>
              {roc.ticks.map((t) => <line key={t} x1="0" x2="1000" y1={10 * (100 - t)} y2={10 * (100 - t)} className="grid-line" />)}
              <line x1="0" y1="1000" x2="1000" y2="0" className="cursor" />
              {roc.series.map((s) => (
                <path key={s.key} d={s.path} fill="none" vectorEffect="non-scaling-stroke" stroke={s.colour} strokeWidth="2.5" strokeDasharray={s.dash} />
              ))}
            </svg>
          </div>
        </div>
        <div className="x-axis" aria-hidden="true">
          {roc.ticks.map((t) => <span key={t} style={{ left: `${t}%` }}>{t}%</span>)}
        </div>
        <p className="axis-title">Share of non-defaults flagged (x) against share of defaults caught (y). Dashed: in time. Solid: out of time.</p>
        </div>
        <ul className="legend-list">
          {roc.series.map((s) => (
            <li key={s.key}>
              <svg width="28" height="10" aria-hidden="true"><line x1="0" x2="28" y1="5" y2="5" stroke={s.colour} strokeWidth="3" strokeDasharray={s.dash === "none" ? undefined : "6 4"} /></svg>
              <span>{s.label}: AUC {s.auc.toFixed(3)}</span>
            </li>
          ))}
        </ul>
      </Figure>

      <Figure
        id="pd-calibration"
        title={cal.title}
        subtitle={cal.subtitle}
        note={cal.note}
        why={why("pd-calibration")}
        table={
          <table>
            <thead>
              <tr><th scope="col">Grade</th><th scope="col">Rows</th><th scope="col">Defaults</th><th scope="col">Predicted PD</th><th scope="col">Observed</th></tr>
            </thead>
            <tbody>
              {cal.oot.map((g) => (
                <tr key={g.grade}><th scope="row">{g.grade}</th><td>{g.rows}</td><td>{g.defaults}</td><td>{pct(g.predicted, 2)}</td><td>{pct(g.observed, 2)}</td></tr>
              ))}
            </tbody>
          </table>
        }
      >
        <ul className="pairs" aria-label={cal.alt}>
          {cal.oot.map((g) => (
            <li key={g.grade}>
              <span className="grade">Grade {g.grade}</span>
              <span className="track" aria-hidden="true"><i className="predicted" style={{ width: `${g.predictedWidth}%` }} /><i className="observed" style={{ width: `${g.observedWidth}%` }} /></span>
              <span className="values">{pct(g.predicted, 2)} predicted, {g.observed === null ? MARK : pct(g.observed, 2)} observed</span>
            </li>
          ))}
        </ul>
        <p className="key-line"><i className="swatch predicted" /> predicted PD <i className="swatch observed" /> observed default rate, out of time. Log scale.</p>
      </Figure>

      <Figure
        id="pd-points"
        title={pts.title}
        subtitle={pts.subtitle}
        note={pts.note}
        why={why("pd-points")}
        table={
          <table>
            <thead>
              <tr><th scope="col">Variable, group</th><th scope="col">Points</th><th scope="col">Rows</th><th scope="col">Defaults</th></tr>
            </thead>
            <tbody>
              {pts.variables.flatMap((v) => v.bins.map((b) => (
                <tr key={`${v.variable}-${b.bin}`}><th scope="row">{v.label}, {b.bin}{b.members ? ` (all: ${b.members.join(", ")})` : ""}</th><td>{b.points.toFixed(0)}</td><td>{b.rows}</td><td>{b.defaults}</td></tr>
              )))}
            </tbody>
          </table>
        }
      >
        <div className="points" role="img" aria-label={pts.alt}>
          {pts.variables.map((v) => (
            <div key={v.variable} className="points-var">
              <h3>{v.label} <span>{v.range.toFixed(0)} points between best and worst</span></h3>
              <ul className="bars">
                {v.bins.map((b) => (
                  <li key={b.bin}>
                    <span>{b.bin}</span>
                    <span className="track" aria-hidden="true"><i style={{ width: `${b.width}%` }} /></span>
                    <span>{b.points.toFixed(0)}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Figure>
    </>
  );
}
